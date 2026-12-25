"""Keeps jobs in SQLite so the queue and history survive a restart."""

import json
import sqlite3
from dataclasses import asdict, fields
from pathlib import Path

from .models import Job, State

SCHEMA_VERSION = 1


class Store:
    def __init__(self, path: Path | str):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path)
        version = self._db.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            self._db.close()
            raise RuntimeError(f"{path} was written by a newer version of ZDM")
        self._db.execute("PRAGMA journal_mode = WAL")
        with self._db:
            self._db.execute("CREATE TABLE IF NOT EXISTS jobs "
                             "(id TEXT PRIMARY KEY, created_at REAL NOT NULL, data TEXT NOT NULL)")
            self._db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def save(self, job: Job) -> None:
        with self._db:
            self._db.execute("INSERT OR REPLACE INTO jobs VALUES (?, ?, ?)",
                             (job.id, job.created_at, json.dumps(asdict(job))))

    def all(self) -> list[Job]:
        known = {f.name for f in fields(Job)}
        jobs = []
        for (data,) in self._db.execute("SELECT data FROM jobs ORDER BY created_at, rowid"):
            stored = {k: v for k, v in json.loads(data).items() if k in known}
            stored["state"] = State(stored["state"])
            jobs.append(Job(**stored))
        return jobs

    def delete(self, job_id: str) -> None:
        with self._db:
            self._db.execute("DELETE FROM jobs WHERE id = ?", (job_id,))

    def close(self) -> None:
        self._db.close()
