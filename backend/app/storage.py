"""CSV-backed study records and a regenerable audio-first master table."""

import csv
import os
import re
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from .config import DATA, LEGACY_DIRECTORIES, RECORD_TYPES, RUNTIME
from .csv_records import read_records, record_rows
from .master_csv import master_table


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def identifier(prefix):
    return f"{prefix}-{uuid4().hex[:12]}"


def atomic_csv(path, columns, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f".{uuid4().hex}.tmp")
    try:
        with temporary.open("w", newline="", encoding="utf-8") as output:
            writer = csv.DictWriter(output, fieldnames=columns, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
            output.flush()
            os.fsync(output.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


class Store:
    def __init__(self, data=DATA, runtime=RUNTIME):
        self.data = Path(data)
        self.runtime = Path(runtime)
        self.lock = RLock()
        self.details = self.data / "ratings" / "clips"
        self.master = self.data / "ratings" / "master.csv"
        self.runtime.mkdir(parents=True, exist_ok=True)
        self.details.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def writing(self):
        """Serialize API/worker writes before reading, replacing, and refreshing CSVs."""
        with self.lock, (self.data / "ratings" / ".storage.lock").open("a+b") as lock:
            if os.name == "nt":
                import msvcrt

                if lock.seek(0, os.SEEK_END) == 0:
                    lock.write(b"0")
                    lock.flush()
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
            else:
                import fcntl

                fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                if os.name == "nt":
                    lock.seek(0)
                    msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    def records(self):
        records = {}
        for path in sorted(self.details.glob("*.csv")):
            for category, record in read_records(path):
                key = (category, record["id"])
                if category not in RECORD_TYPES or key in records:
                    raise ValueError(f"Duplicate or unknown CSV record: {key}")
                records[key] = record
        return records

    def get(self, category, record_id):
        return self.records()[(category, record_id)]

    def list(self, category):
        return [
            record
            for (kind, _), record in sorted(self.records().items())
            if kind == category
        ]

    def assign_raters(self, records):
        """Keep P/D identities stable, including after sandbox records are cleared."""
        experiments = [
            record for (kind, _), record in records.items() if kind == "experiments"
        ]
        sessions = sorted(
            (record for (kind, _), record in records.items() if kind == "sessions"),
            key=lambda item: (item["created_at"], item["id"]),
        )
        assigned = [
            session["csv_rater_id"] for session in sessions if "csv_rater_id" in session
        ]
        if len(assigned) != len(set(assigned)):
            raise ValueError("Participant/demo column identities must be unique")
        for session in sessions:
            experiment = records[("experiments", session["experiment_id"])]
            prefix = "D" if session["sandbox"] else "P"
            counter = f"csv_next_{prefix}"
            used = [
                int(item["csv_rater_id"][1:])
                for item in sessions
                if item.get("csv_rater_id", "").startswith(prefix)
            ]
            next_id = max(
                [item.get(counter, 1) for item in experiments]
                + [number + 1 for number in used]
            )
            if "csv_rater_id" not in session:
                session["csv_rater_id"] = f"{prefix}{next_id:02}"
                experiment[counter] = next_id + 1
        for (kind, _), record in records.items():
            if kind == "participants":
                record["csv_rater_id"] = records[("sessions", record["session_id"])][
                    "csv_rater_id"
                ]

    def location(self, category, record, records):
        if category == "clips":
            clip_id = record["id"]
        elif category in ("reference", "predictions", "participants"):
            clip_id = record["clip_id"]
        elif category == "sessions":
            clip_id = record["order"][0]
        else:
            pack = (
                record if category == "packs" else records[("packs", record["pack_id"])]
            )
            clip_id = pack["items"][0]["clip_id"]
        if (
            not re.fullmatch(r"[A-Za-z0-9_-]+", clip_id)
            or ("clips", clip_id) not in records
        ):
            raise ValueError(f"Missing or invalid clip for {category}: {record['id']}")
        return self.details / f"{clip_id}.csv"

    def persist(self, records):
        self.assign_raters(records)
        grouped = {}
        for (category, _), record in sorted(records.items()):
            grouped.setdefault(self.location(category, record, records), []).append(
                (category, record)
            )
        # Replace only changed detail files. Each file is a complete atomic record set.
        for path, values in grouped.items():
            if path.exists() and read_records(path) == values:
                continue
            columns, rows = record_rows(values)
            atomic_csv(path, columns, rows)
        columns, rows = master_table(records)
        atomic_csv(self.master, columns, rows)

    def rebuild(self):
        legacy = [
            path
            for directory in LEGACY_DIRECTORIES.values()
            for path in (self.data / directory).glob("*.json")
        ]
        if legacy:
            raise ValueError(
                "Legacy JSON data found. Stop collection and run: python -m app.migrate_csv"
            )
        with self.writing():
            self.persist(self.records())

    def save(self, category, value):
        if category not in RECORD_TYPES or not re.fullmatch(
            r"[A-Za-z0-9_-]+", value["id"]
        ):
            raise ValueError("Invalid CSV record identity")
        with self.writing():
            records = self.records()
            records[(category, value["id"])] = value
            self.persist(records)
        return value

    def delete(self, category, record_id):
        if category not in ("participants", "sessions"):
            raise ValueError("Only sandbox sessions and ratings can be deleted")
        with self.writing():
            records = self.records()
            record = records[(category, record_id)]
            if not record.get("sandbox"):
                raise ValueError("Real participant records cannot be deleted")
            del records[(category, record_id)]
            self.persist(records)

    def snapshot(self, destination):
        """Archive the actual CSV records, rather than a separate database."""
        with self.writing():
            self.persist(self.records())
            destination.parent.mkdir(parents=True, exist_ok=True)
            with ZipFile(destination, "w", ZIP_DEFLATED) as archive:
                for path in [self.master, *sorted(self.details.glob("*.csv"))]:
                    archive.write(path, path.relative_to(self.data).as_posix())


store = Store()
