"""One-time, verified JSON-to-CSV migration: python -m app.migrate_csv."""

import copy
import hashlib
import json
import shutil
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from .config import LEGACY_DIRECTORIES
from .storage import Store, store


def verify(original, migrated, exact=True):
    if (
        exact and original.keys() != migrated.keys()
    ) or not original.keys() <= migrated.keys():
        raise ValueError("Migration changed the set of saved records")
    for key, record in original.items():
        restored = {field: migrated[key][field] for field in record}
        if restored != record:
            raise ValueError(f"Migration changed record {key}")


def migrate(target=store):
    files = [
        (category, path)
        for category, directory in LEGACY_DIRECTORIES.items()
        for path in sorted((target.data / directory).glob("*.json"))
    ]
    if not files:
        target.rebuild()
        return {"records": len(target.records()), "migrated": False}
    original = {}
    for category, path in files:
        record = json.loads(path.read_text())
        if path.stem != record["id"]:
            raise ValueError(f"Record filename/identity mismatch: {path}")
        original[(category, record["id"])] = record
    audio = {
        record["file"]: hashlib.sha256(
            (target.data / record["file"]).read_bytes()
        ).hexdigest()
        for (category, _), record in original.items()
        if category == "clips"
    }
    for (category, _), record in original.items():
        if category == "clips" and audio[record["file"]] != record["sha256"]:
            raise ValueError(f"Audio checksum mismatch: {record['file']}")
    with target.writing():
        existing = target.records()
        overlap = {key: value for key, value in original.items() if key in existing}
        verify(overlap, existing, exact=False)
        if original.keys() <= existing.keys():
            verify(original, existing, exact=False)
        else:
            if not existing.keys() <= original.keys():
                raise ValueError("Partial migration contains unrelated CSV records")
            with tempfile.TemporaryDirectory(dir=target.runtime) as temporary:
                candidate = Store(Path(temporary) / "data", Path(temporary) / "runtime")
                candidate.persist(copy.deepcopy(original))
                verify(original, candidate.records())
                for path in sorted(candidate.details.glob("*.csv")):
                    destination = target.details / path.name
                    temporary_file = destination.with_suffix(".migration.tmp")
                    shutil.copyfile(path, temporary_file)
                    temporary_file.replace(destination)
                target.persist(target.records())
        verify(original, target.records(), exact=False)
        if any(
            hashlib.sha256((target.data / name).read_bytes()).hexdigest() != digest
            for name, digest in audio.items()
        ):
            raise ValueError("Audio changed during migration")
        # Keep a local recovery archive before removing the obsolete data files.
        backup = target.runtime / "before-csv-migration.zip"
        if not backup.exists():
            with ZipFile(backup, "w", ZIP_DEFLATED) as archive:
                for _, path in files:
                    archive.write(path, path.relative_to(target.data).as_posix())
        for _, path in files:
            path.unlink()
        directories = {
            target.data / directory for directory in LEGACY_DIRECTORIES.values()
        }
        for directory in sorted(
            directories, key=lambda path: len(path.parts), reverse=True
        ):
            placeholder = directory / ".gitkeep"
            if placeholder.exists():
                placeholder.unlink()
            if directory.is_dir() and not any(directory.iterdir()):
                directory.rmdir()
        for directory in (
            target.data / "ratings" / "models",
            target.data / "experiments",
        ):
            placeholder = directory / ".gitkeep"
            if placeholder.exists():
                placeholder.unlink()
            if directory.is_dir() and not any(directory.iterdir()):
                directory.rmdir()
    return {
        "records": len(target.records()),
        "audio_files": len(audio),
        "migrated": True,
    }


if __name__ == "__main__":
    print(migrate())
