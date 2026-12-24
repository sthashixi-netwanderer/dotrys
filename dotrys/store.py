"""Single-process durable queue. All read-modify-write operations share one lock."""

import json
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from .identity import keys_for_job
from .models import JobRequest, Settings

RUNNING = {"probing", "downloading", "processing"}
TERMINAL = {"completed", "failed", "cancelled"}


def timestamp() -> str:
    return datetime.now(UTC).isoformat()


class Store:
    def __init__(self, path: Path):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS config (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS archive (key TEXT PRIMARY KEY, label TEXT, created_at TEXT NOT NULL)"
        )
        self.db.commit()
        existing = self.list()
        with self.lock, self.db:
            for job in existing:
                self._archive(job)
        for job in existing:
            if job["status"] in RUNNING:
                self.update(job["id"], status="paused", speed=0, eta=None, retry_at=None,
                            error="Interrupted by application restart. Resume when ready.")

    def _archive(self, job: dict) -> None:
        label = (job.get("title") or "")[:200]
        created = job.get("created_at") or timestamp()
        self._insert_archive(keys_for_job(job), label, created)

    def _insert_archive(self, keys: set[str], label: str, created: str) -> None:
        for key in keys:
            self.db.execute(
                "INSERT OR IGNORE INTO archive (key, label, created_at) VALUES (?, ?, ?)",
                (key, label[:200], created),
            )

    def record_archive(self, keys: set[str], label: str = "") -> None:
        """Persist extra source keys discovered from downloaded files on disk."""
        if not keys:
            return
        with self.lock, self.db:
            self._insert_archive(keys, label, timestamp())

    def archive_keys(self) -> set[str]:
        with self.lock:
            rows = self.db.execute("SELECT key FROM archive").fetchall()
        return {row[0] for row in rows}

    def create(self, request: JobRequest) -> dict:
        now = timestamp()
        job_id = uuid4().hex
        job = {**request.model_dump(mode="json"), "id": job_id, "folder": job_id, "status": "queued",
               "title": request.filename or request.url, "downloaded": 0, "total": None,
               "speed": 0, "eta": None, "error": None, "engine": None,
               "auto_retries": 0, "retry_at": None,
               "created_at": now, "updated_at": now, "completed_at": None, "current_item": None}
        with self.lock, self.db:
            self.db.execute("INSERT INTO jobs VALUES (?, ?)", (job["id"], json.dumps(job)))
            self._archive(job)
        return job

    @staticmethod
    def _normalize(job: dict) -> dict:
        job.setdefault("auto_retries", 0)
        job.setdefault("retry_at", None)
        return job

    def get(self, job_id: str) -> dict:
        with self.lock:
            row = self.db.execute("SELECT payload FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not row:
            raise KeyError(job_id)
        return self._normalize(json.loads(row[0]))

    def list(self) -> list[dict]:
        with self.lock:
            rows = self.db.execute("SELECT payload FROM jobs ORDER BY rowid DESC").fetchall()
        return [self._normalize(json.loads(row[0])) for row in rows]

    def update(self, job_id: str, **fields) -> dict:
        with self.lock, self.db:
            job = self.get(job_id)
            job.update(fields, updated_at=timestamp())
            self.db.execute("UPDATE jobs SET payload = ? WHERE id = ?", (json.dumps(job), job_id))
        return job

    def transition(self, job_id: str, action: str) -> dict:
        with self.lock:
            job = self.get(job_id)
            allowed = {
                "pause": ({"queued", *RUNNING}, "paused"),
                "resume": ({"paused"}, "queued"),
                "cancel": ({"queued", "paused", *RUNNING}, "cancelled"),
                "retry": ({"failed", "cancelled"}, "queued"),
            }
            if action not in allowed or job["status"] not in allowed[action][0]:
                raise ValueError(f"Cannot {action} a {job['status']} download")
            fields = {"status": allowed[action][1], "speed": 0, "eta": None, "error": None,
                      "retry_at": None}
            if action == "retry":
                fields["auto_retries"] = 0
            return self.update(job_id, **fields)

    def delete(self, job_id: str) -> None:
        with self.lock, self.db:
            if self.get(job_id)["status"] in {*RUNNING, "queued"}:
                raise ValueError("Pause or cancel the download before removing it")
            self.db.execute("DELETE FROM jobs WHERE id = ?", (job_id,))

    def settings(self) -> dict:
        with self.lock:
            row = self.db.execute("SELECT value FROM config WHERE key = 'settings'").fetchone()
        return Settings.model_validate_json(row[0]).model_dump() if row else Settings().model_dump()

    def set_settings(self, values: dict) -> dict:
        settings = Settings(**values).model_dump()
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO config VALUES ('settings', ?)",
                            (json.dumps(settings),))
        return settings

    def close(self) -> None:
        with self.lock:
            self.db.close()
