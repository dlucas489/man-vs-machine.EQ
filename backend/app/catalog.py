# import clips and labels from CSV and approved source

import csv
import hashlib
import io
import shutil
import tarfile
import tempfile
import zipfile
from contextlib import ExitStack
from pathlib import Path, PurePosixPath
from urllib.parse import quote, urlsplit, urlunsplit

import httpx
import soundfile as sf

from .config import DATA, RUNTIME
from .schemas import PackImport, normalize
from .storage import identifier, store, timestamp

MAX_CLIP_BYTES = 100 * 1024 * 1024


def public_source(value):
    parsed = urlsplit(value)
    if parsed.scheme in ("http", "https"):
        host = parsed.hostname or ""
        if parsed.port:
            host += f":{parsed.port}"
        return urlunsplit((parsed.scheme, host, parsed.path, "", ""))
    return Path(value).name


def download(url, destination):
    if urlsplit(url).scheme not in ("http", "https"):
        raise ValueError("Download sources must use HTTP or HTTPS")
    with httpx.stream("GET", url, follow_redirects=True, timeout=120) as response:
        response.raise_for_status()
        with destination.open("wb") as output:
            for chunk in response.iter_bytes():
                output.write(chunk)


def pack_detail(pack_id):
    records = store.records()
    pack = records[("packs", pack_id)]
    return {
        **pack,
        "clips": [
            {
                **records[("clips", item["clip_id"])],
                "source_id": item["source_id"],
                "reference": records[("reference", item["reference_id"])],
            }
            for item in pack["items"]
        ],
    }


def rename_audio(clip_id, name):
    name = name.strip()
    if not 1 <= len(name) <= 200:
        raise ValueError("Audio names must contain between 1 and 200 characters")
    with store.writing():
        records = store.records()
        clip = records[("clips", clip_id)]
        clip["name"] = name
        store.persist(records)
    return clip


def rename_pack(pack_id, name):
    name = name.strip()
    if not 1 <= len(name) <= 200:
        raise ValueError("Audio Pack names must contain between 1 and 200 characters")
    with store.writing():
        records = store.records()
        pack = records[("packs", pack_id)]
        pack["name"] = name
        store.persist(records)
    return pack


def import_pack(request: PackImport):
    if not request.source_root.strip() and not request.archive_url.strip():
        raise ValueError("Supply an audio folder, base URL, or archive URL")
    rows = list(csv.DictReader(io.StringIO(request.csv.lstrip("\ufeff"))))
    required = {"clip_id", "path", "valence", "arousal", "dominance"}
    if not rows or not required.issubset(rows[0]):
        raise ValueError(
            "CSV needs clip_id,path,valence,arousal,dominance columns and at least one row"
        )
    if len(rows) > 500:
        raise ValueError("Select at most 500 clips per pack")
    if len({row["clip_id"] for row in rows}) != len(rows):
        raise ValueError("CSV clip IDs must be unique")
    scale = request.reference_scale.model_dump()
    prepared = []
    for row in rows:
        relative = PurePosixPath(row["path"])
        if (
            not row["clip_id"].strip()
            or not row["path"].strip()
            or relative.is_absolute()
            or ".." in relative.parts
            or "\\" in row["path"]
        ):
            raise ValueError(
                "Use nonempty clip IDs and relative audio paths without parent traversal"
            )
        raw = {
            dimension: float(row[dimension])
            for dimension in ("valence", "arousal", "dominance")
        }
        prepared.append((row, raw, normalize(raw, scale)))
    created = timestamp()
    records = []
    with tempfile.TemporaryDirectory(dir=RUNTIME) as temporary, ExitStack() as stack:
        directory = Path(temporary)
        archive = None
        members = {}
        archive_names = []
        if request.archive_url:
            archive_path = directory / "archive"
            download(request.archive_url, archive_path)
            if zipfile.is_zipfile(archive_path):
                archive = stack.enter_context(zipfile.ZipFile(archive_path))
                names = archive.namelist()
            else:
                archive = stack.enter_context(tarfile.open(archive_path, "r:*"))
                names = [
                    member.name for member in archive.getmembers() if member.isfile()
                ]
            archive_names = names
            for name in names:
                members.setdefault(PurePosixPath(name).name, []).append(name)
        for index, (row, raw, normalized) in enumerate(prepared):
            staged = directory / f"clip-{index}"
            relative = row["path"]
            if archive:
                names = (
                    [relative]
                    if relative in archive_names
                    else members.get(PurePosixPath(relative).name, [])
                )
                if len(names) != 1:
                    raise ValueError(f"Archive needs exactly one match for {relative}")
                if isinstance(archive, zipfile.ZipFile):
                    if archive.getinfo(names[0]).file_size > MAX_CLIP_BYTES:
                        raise ValueError(f"Audio file is too large: {relative}")
                    source = archive.open(names[0])
                else:
                    member = archive.getmember(names[0])
                    if member.size > MAX_CLIP_BYTES:
                        raise ValueError(f"Audio file is too large: {relative}")
                    source = archive.extractfile(member)
                with source, staged.open("wb") as output:
                    shutil.copyfileobj(source, output)
            elif urlsplit(request.source_root).scheme in ("http", "https"):
                download(
                    request.source_root.rstrip("/") + "/" + quote(relative, safe="/"),
                    staged,
                )
            else:
                folder = Path(request.source_root).expanduser().resolve()
                source = (folder / relative).resolve()
                if not source.is_relative_to(folder):
                    raise ValueError("Audio path leaves the supplied corpus folder")
                shutil.copyfile(source, staged)
            if staged.stat().st_size > MAX_CLIP_BYTES:
                raise ValueError(f"Audio file is too large: {relative}")
            info = sf.info(staged)
            if info.duration <= 0:
                raise ValueError(f"Audio is empty: {relative}")
            digest = hashlib.sha256(staged.read_bytes()).hexdigest()
            clip_id = f"clip-{digest[:24]}"
            suffix = PurePosixPath(relative).suffix.lower() or ".wav"
            if suffix not in (".wav", ".flac", ".ogg", ".mp3"):
                raise ValueError("Use WAV, FLAC, OGG, or MP3 audio")
            target = DATA / "audio" / "files" / f"{digest}{suffix}"
            target.parent.mkdir(parents=True, exist_ok=True)
            clip = {
                "id": clip_id,
                "sha256": digest,
                "file": target.relative_to(DATA).as_posix(),
                "duration": info.duration,
                "sample_rate": info.samplerate,
                "channels": info.channels,
            }
            # Reuse the exact stored asset and metadata when another pack includes it.
            try:
                clip = store.get("clips", clip_id)
            except KeyError:
                pass
            reference = {
                "id": identifier("reference"),
                "clip_id": clip_id,
                "raw": raw,
                "normalized": normalized,
                "scale": scale,
                "dataset": request.dataset,
                "source_id": row["clip_id"],
                "created_at": created,
            }
            records.append((clip, reference, row["clip_id"]))
            if not target.exists():
                shutil.copyfile(staged, target)
    if len({clip["id"] for clip, _, _ in records}) != len(records):
        raise ValueError(
            "A pack cannot contain duplicate audio, even under different names"
        )
    for clip, reference, _ in records:
        store.save("clips", clip)
        store.save("reference", reference)
    pack = {
        "id": identifier("pack"),
        "name": request.name,
        "dataset": request.dataset,
        "notes": request.notes,
        "created_at": created,
        "source": public_source(request.archive_url or request.source_root),
        "items": [
            {
                "clip_id": clip["id"],
                "reference_id": reference["id"],
                "source_id": source_id,
            }
            for clip, reference, source_id in records
        ],
    }
    return store.save("packs", pack)


def select_pack(request):
    parent = store.get("packs", request.parent_pack_id)
    chosen = set(request.clip_ids)
    available = {item["clip_id"] for item in parent["items"]}
    if not chosen.issubset(available) or len(chosen) != len(request.clip_ids):
        raise ValueError("Choose unique clips from the parent pack")
    return store.save(
        "packs",
        {
            "id": identifier("pack"),
            "name": request.name,
            "dataset": parent["dataset"],
            "notes": request.notes,
            "created_at": timestamp(),
            "parent_pack_id": parent["id"],
            "source": parent["source"],
            "items": [item for item in parent["items"] if item["clip_id"] in chosen],
        },
    )


def delete_pack(pack_id):
    from .inference import runs

    # An interrupted worker must not permanently prevent pack deletion.
    runs()
    with store.writing():
        records = store.records()
        records[("packs", pack_id)]
        experiments = [
            record["name"] for (kind, _), record in records.items()
            if kind == "experiments" and record["pack_id"] == pack_id
        ]
        if experiments:
            raise ValueError(
                "Delete the experiments using this Audio Pack first: "
                + ", ".join(experiments)
            )
        pack_runs = [
            key for key, record in records.items()
            if key[0] == "runs" and record["pack_id"] == pack_id
        ]
        if any(records[key]["status"] in ("pending", "running") for key in pack_runs):
            raise ValueError("Wait for this Audio Pack to finish preparing before deleting it")
        # Keep shared audio, references, and predictions available to other packs.
        # Remove run records first because their CSV location depends on the pack.
        for key in pack_runs:
            del records[key]
        store.persist(records)
        del records[("packs", pack_id)]
        store.persist(records)
    return {"deleted": pack_id}
