"""Readable JSON records with a rebuildable SQLite index.

JSON is authoritative. Each replacement is atomic; the index is rebuilt at startup.
Run one API process and collect participant data on one designated machine.
"""

import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from uuid import uuid4

from .config import CATEGORIES, DATA, RUNTIME


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def identifier(prefix):
    return f"{prefix}-{uuid4().hex[:12]}"


def atomic_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f".{uuid4().hex}.tmp")
    try:
        temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


class Store:
    def __init__(self):
        self.lock = RLock()
        RUNTIME.mkdir(parents=True, exist_ok=True)
        self.database = RUNTIME / "study.sqlite3"
        with self.connect() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS records (category TEXT, id TEXT, payload TEXT, PRIMARY KEY(category, id))"
            )
        for directory in CATEGORIES.values():
            (DATA / directory).mkdir(parents=True, exist_ok=True)

    def connect(self):
        return sqlite3.connect(self.database, timeout=30)

    def path(self, category, record_id):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", record_id):
            raise ValueError("Invalid record identifier")
        return DATA / CATEGORIES[category] / f"{record_id}.json"

    def rebuild(self):
        with self.lock, self.connect() as db:
            db.execute("DELETE FROM records")
            for category, directory in CATEGORIES.items():
                for path in sorted((DATA / directory).glob("*.json")):
                    value = json.loads(path.read_text())
                    if value["id"] != path.stem:
                        raise ValueError(f"Record ID does not match filename: {path}")
                    db.execute(
                        "INSERT INTO records VALUES (?, ?, ?)",
                        (category, value["id"], json.dumps(value)),
                    )

    def save(self, category, value):
        with self.lock:
            atomic_json(self.path(category, value["id"]), value)
            with self.connect() as db:
                db.execute(
                    "INSERT OR REPLACE INTO records VALUES (?, ?, ?)",
                    (category, value["id"], json.dumps(value)),
                )
        return value

    def get(self, category, record_id):
        # Reading the authoritative file also sees updates from inference workers.
        path = self.path(category, record_id)
        if not path.exists():
            raise KeyError(f"{category}: {record_id} was not found")
        return json.loads(path.read_text())

    def list(self, category):
        with self.connect() as db:
            rows = db.execute(
                "SELECT payload FROM records WHERE category = ? ORDER BY id",
                (category,),
            ).fetchall()
        return [json.loads(row[0]) for row in rows]

    def delete(self, category, record_id):
        with self.lock:
            self.path(category, record_id).unlink(missing_ok=True)
            with self.connect() as db:
                db.execute(
                    "DELETE FROM records WHERE category = ? AND id = ?",
                    (category, record_id),
                )


store = Store()
