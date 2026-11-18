# import clips and labels from CSV and approved source

import csv
import hashlib
import io
import json
import shutil
import tarfile
import tempfile
import zipfile
from contextlib import ExitStack
from pathlib import Path, PurePosixPath
from urllib.parse import quote, urlsplit, urlunsplit

import httpx
import soundfile as sf

from .config import DATA, ROOT, RUNTIME
from .schemas import PackImport, PackSource, normalize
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
                "reference": records.get(("reference", item.get("reference_id"))),
                **({"contains_beep": item["contains_beep"]} if "contains_beep" in item else {}),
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
    if request.bundled_beeps:
        if not request.non_speech:
            raise ValueError("Choose Non-Speech Audio to use the bundled beeps")
        folder = ROOT / "data" / "audio" / "beeps-and-nonbeeps"
        with (folder / "answer-key.json").open(encoding="utf-8") as source:
            trials = json.load(source)["trials"]
        index = io.StringIO()
        writer = csv.writer(index)
        writer.writerow(("clip_id", "path", "contains_beep"))
        writer.writerows((trial["file"], trial["file"], trial["contains_beep"]) for trial in trials)
        request = request.model_copy(update={
            "dataset": "Beeps and Nonbeeps",
            "source_root": str(folder),
            "archive_url": "",
            "csv": index.getvalue(),
        })
    if not request.source_root.strip() and not request.archive_url.strip():
        raise ValueError("Supply an audio folder, base URL, or archive URL")
    rows = list(csv.DictReader(io.StringIO(request.csv.lstrip("\ufeff"))))
    columns = ["clip_id", "path"]
    if not request.non_speech:
        columns.extend(("valence", "arousal", "dominance"))
    if not rows or not set(columns).issubset(rows[0]):
        raise ValueError(f"CSV needs {', '.join(columns)} columns and at least one row")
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
        reference = None
        item = {"source_id": row["clip_id"]}
        if request.non_speech:
            label = (row.get("contains_beep") or "").strip().lower()
            if label:
                if label not in ("true", "false"):
                    raise ValueError("contains_beep must be true or false")
                item["contains_beep"] = label == "true"
        else:
            raw = {
                dimension: float(row[dimension])
                for dimension in ("valence", "arousal", "dominance")
            }
            reference = {"raw": raw, "normalized": normalize(raw, scale), "scale": scale}
        prepared.append((row, item, reference))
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
        for index, (row, item, reference) in enumerate(prepared):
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
            # Identical silence can represent several named trials in an audio check.
            identity = hashlib.sha256(f"{digest}:{item['source_id']}".encode()).hexdigest()
            clip_id = f"check-{identity[:24]}" if request.non_speech else f"clip-{digest[:24]}"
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
            item["clip_id"] = clip_id
            if reference is not None:
                reference.update(
                    id=identifier("reference"),
                    clip_id=clip_id,
                    dataset=request.dataset,
                    source_id=item["source_id"],
                    created_at=created,
                )
                item["reference_id"] = reference["id"]
            records.append((clip, item, reference))
            if not target.exists():
                shutil.copyfile(staged, target)
    if len({clip["id"] for clip, _, _ in records}) != len(records):
        raise ValueError(
            "A pack cannot contain duplicate audio, even under different names"
        )
    pack = {
        "id": identifier("pack"),
        "name": request.name,
        "dataset": request.dataset,
        "notes": request.notes,
        "created_at": created,
        "source": public_source(request.archive_url or request.source_root),
        "items": [item for _, item, _ in records],
        "non_speech": request.non_speech,
    }
    with store.writing():
        saved = store.records()
        for clip, _, reference in records:
            saved.setdefault(("clips", clip["id"]), clip)
            if reference is not None:
                saved[("reference", reference["id"])] = reference
        saved[("packs", pack["id"])] = pack
        store.persist(saved)
    return pack


def select_pack(request):
    sources = request.sources or [PackSource(
        pack_id=request.parent_pack_id, clip_ids=request.clip_ids
    )]
    parent_ids = [source.pack_id for source in sources]
    clip_ids = [clip_id for source in sources for clip_id in source.clip_ids]
    if len(set(parent_ids)) != len(parent_ids) or len(set(clip_ids)) != len(clip_ids):
        raise ValueError("Choose each source pack and clip only once")

    with store.writing():
        records = store.records()
        parents = [records[("packs", pack_id)] for pack_id in parent_ids]
        items = []
        for source, parent in zip(sources, parents):
            chosen = set(source.clip_ids)
            matches = [item for item in parent["items"] if item["clip_id"] in chosen]
            if len(matches) != len(chosen):
                raise ValueError("Choose clips that belong to the selected source Audio Pack")
            items.extend(matches)
        if not request.non_speech and any(not item.get("reference_id") for item in items):
            raise ValueError("Choose Non-Speech Audio to include clips without VAD references")

        pack = {
            "id": identifier("pack"),
            "name": request.name,
            "dataset": parents[0]["dataset"] if len(parents) == 1 else "Multiple audio sources",
            "notes": request.notes,
            "created_at": timestamp(),
            "source": parents[0]["source"] if len(parents) == 1 else "Audio Pack selection",
            "items": items,
            "non_speech": request.non_speech,
        }
        if len(parents) == 1:
            pack["parent_pack_id"] = parent_ids[0]
        else:
            pack["parent_pack_ids"] = parent_ids
        records[("packs", pack["id"])] = pack
        store.persist(records)
    return pack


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
