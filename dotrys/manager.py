"""Bounded queue scheduler with cooperative cancellation and durable progress."""

import os
import re
import signal
import subprocess
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

from .config import Config
from .collections import collection_kind_for, is_shortdrama, is_youtube_collection
from .direct import DownloadStopped, download_direct
from .media import choose_engine, run_worker, worker_payload
from .history import keys_for_download_folder, reconcile_download_history
from .models import JobRequest
from .security import safe_filename, validate_public_url
from .store import RUNNING, Store, timestamp
from . import thumbnails


AUTO_RETRY_DELAYS = (2.0, 6.0)
_RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}
_RETRYABLE_MESSAGE = re.compile(
    r"not a bot|sign in to confirm|login required|--cookies|"
    r"cookies are no longer valid|been rotated in the browser|"
    r"http error (?:408|429|5\d\d)|connection reset|connection refused|connection aborted|"
    r"timed out|timeout|temporary failure|network is unreachable|"
    r"remote end closed connection|unable to download webpage|"
    r"service unavailable|bad gateway|gateway timeout|too many requests",
    re.I,
)


def is_retryable_failure(error: BaseException) -> bool:
    """Only transient network and YouTube bot-check failures get automatic retries."""
    if isinstance(error, httpx.HTTPStatusError):
        return error.response.status_code in _RETRYABLE_STATUS
    if isinstance(error, (httpx.TransportError, ConnectionError, TimeoutError)):
        return True
    return bool(_RETRYABLE_MESSAGE.search(str(error)))


def _kill_orphan(pid: int) -> None:
    """Kill a worker left by a crashed service, after verifying its identity when possible."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                       capture_output=True, timeout=10, check=False)
        return
    proc = Path(f"/proc/{pid}")
    try:
        command = (proc / "cmdline").read_bytes()
    except OSError:
        return  # Already gone, or no /proc on this platform: never signal an unverified PID.
    if b"dotrys.media_worker" not in command:
        return  # PID was reused by an unrelated process.
    try:
        os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def _friendly_folder(title: str, job_id: str) -> str:
    """Readable, filesystem-safe, short enough for common 255-byte limits."""
    suffix = f" [{job_id[:8]}]"
    name = safe_filename(title)
    limit = 180 - len(suffix.encode())
    if len(name.encode("utf-8")) > limit:
        name = name.encode("utf-8")[:limit].decode("utf-8", "ignore").rstrip(" .")
    return (name or "download") + suffix


def _collection_folder(title: str | None, collection_id: str) -> str:
    suffix = f" [{collection_id[-8:]}]"
    fallback = "Short drama" if collection_kind_for(collection_id) == "tiktok-shortdrama" else "Playlist"
    name = safe_filename(title or fallback)
    limit = 180 - len(suffix.encode())
    if len(name.encode("utf-8")) > limit:
        name = name.encode("utf-8")[:limit].decode("utf-8", "ignore").rstrip(" .")
    return (name or fallback) + suffix


class Manager:
    def __init__(self, store: Store, config: Config):
        self.store, self.config = store, config
        self.lock = threading.RLock()
        self.stopping = threading.Event()
        self.wake = threading.Event()
        self.active: dict[str, tuple[threading.Event, threading.Thread]] = {}
        self.scheduler: threading.Thread | None = None

    def start(self) -> None:
        with self.lock:
            if self.scheduler is not None:
                return
            reconcile_download_history(self.store, self.config.download_dir)
            for job in self.store.list():
                if job.get("worker_pid"):
                    _kill_orphan(int(job["worker_pid"]))
                    self.store.update(job["id"], worker_pid=None)
            for job in self.store.list():
                if job["status"] not in RUNNING | {"queued"}:
                    self._promote_folder(job["id"])
            self.scheduler = threading.Thread(target=self._schedule, name="dotrys-scheduler", daemon=True)
            self.scheduler.start()

    def submit(self, request: JobRequest) -> dict:
        if is_shortdrama(request.url) and not request.collection_id:
            raise ValueError(
                "TikTok short-drama links expand into episodes. Inspect the link or use the "
                "episode picker so Dotrys can queue the episodes."
            )
        if is_youtube_collection(request.url) and request.playlist and not request.collection_id:
            raise ValueError(
                "YouTube playlists and albums expand into tracks. Inspect the link or wait for "
                "the track list so Dotrys can queue each track in a collection."
            )
        validate_public_url(request.url, self.config.allow_private_network)
        with self.lock:
            if self.stopping.is_set():
                raise ValueError("Dotrys is shutting down")
            job = self.store.create(request)
            self.wake.set()
            return job

    def action(self, job_id: str, action: str) -> dict:
        with self.lock:
            if action == "delete":
                if job_id in self.active:
                    raise ValueError("Download is still stopping; try again in a moment")
                self.store.delete(job_id)
                thumbnails.remove(self.config.data_dir, job_id)
                return {"deleted": True}
            job = self.store.transition(job_id, action)
            if action in {"pause", "cancel"} and job_id in self.active:
                self.active[job_id][0].set()
            self.wake.set()
            return job

    def bulk_action(self, action: str) -> dict:
        if action not in {"pause", "resume", "cancel", "delete"}:
            raise ValueError("Unknown bulk action")
        with self.lock:
            changed = skipped = 0
            for job in self.store.list():
                job_id = job["id"]
                if action == "delete":
                    if job["status"] in RUNNING | {"queued"} or job_id in self.active:
                        skipped += 1
                        continue
                    self.store.delete(job_id)
                    thumbnails.remove(self.config.data_dir, job_id)
                    changed += 1
                    continue
                try:
                    self.store.transition(job_id, action)
                except ValueError:
                    skipped += 1
                    continue
                changed += 1
                if action in {"pause", "cancel"} and job_id in self.active:
                    self.active[job_id][0].set()
            self.wake.set()
            return {"action": action, "changed": changed, "skipped": skipped}

    def _schedule(self) -> None:
        while not self.stopping.is_set():
            with self.lock:
                settings = self.store.settings()
                now = datetime.now(UTC)
                waiting = sorted(self.store.list(), key=lambda j: (-j["priority"], j["created_at"]))
                for job in waiting:
                    if self.stopping.is_set() or len(self.active) >= settings["max_concurrent"]:
                        break
                    if job["status"] != "queued" or job["id"] in self.active:
                        continue
                    if job["scheduled_at"] and datetime.fromisoformat(job["scheduled_at"]) > now:
                        continue
                    retry_at = job.get("retry_at")
                    if retry_at:
                        try:
                            if datetime.fromisoformat(retry_at) > now:
                                continue
                        except (TypeError, ValueError):
                            pass
                    job = self.store.update(job["id"], status="probing", error=None, retry_at=None)
                    job["rate_limit"] = job["rate_limit"] if job["rate_limit"] is not None else settings["rate_limit"]
                    stop = threading.Event()
                    thread = threading.Thread(target=self._run, args=(job, stop),
                                              name="dotrys-job-" + job["id"][:8], daemon=True)
                    self.active[job["id"]] = (stop, thread)
                    thread.start()
            self.wake.wait(0.15)
            self.wake.clear()

    def _run(self, job: dict, stop: threading.Event) -> None:
        job_id = job["id"]
        last_write = 0.0

        def progress(event: dict):
            nonlocal last_write
            now = time.monotonic()
            with self.lock:
                if stop.is_set() or self.store.get(job_id)["status"] not in RUNNING:
                    return
                status_changed = event.get("status") and self.store.get(job_id)["status"] != event["status"]
                if now - last_write >= 0.15 or status_changed or event.get("speed") == 0:
                    self.store.update(job_id, **event)
                    last_write = now

        try:
            engine = choose_engine(job["url"], job["mode"])
            folder = self.job_folder(job_id)
            folder.mkdir(parents=True, exist_ok=True)
            with self.lock:
                if stop.is_set():
                    raise DownloadStopped()
                self.store.update(job_id, engine=engine)
            def validate(url):
                return validate_public_url(url, self.config.allow_private_network)
            if engine == "file":
                result = download_direct(job, folder, stop, progress, validate, self.config.proxy)
                fields = {"title": result.name}
            else:
                validate(job["url"])

                def started(pid):
                    self.store.update(job_id, worker_pid=pid)

                try:
                    fields = run_worker(worker_payload("download", job, folder, self.config),
                                        stop, progress, on_start=started)
                finally:
                    self.store.update(job_id, worker_pid=None)
                    self._record_folder_archive(folder, job.get("title"))
            with self.lock:
                if not stop.is_set() and self.store.get(job_id)["status"] in RUNNING:
                    self.store.update(job_id, **fields, status="completed", speed=0, eta=None,
                                      completed_at=timestamp(), error=None)
        except DownloadStopped:
            pass
        except Exception as exc:
            with self.lock:
                current = self.store.get(job_id)
                if not stop.is_set() and current["status"] in RUNNING:
                    retries = int(current.get("auto_retries") or 0)
                    if is_retryable_failure(exc) and retries < len(AUTO_RETRY_DELAYS):
                        retry_at = (
                            datetime.now(UTC) + timedelta(seconds=AUTO_RETRY_DELAYS[retries])
                        ).isoformat()
                        self.store.update(
                            job_id, status="queued", auto_retries=retries + 1,
                            retry_at=retry_at, speed=0, eta=None, error=None,
                        )
                    else:
                        self.store.update(
                            job_id, status="failed", auto_retries=retries, retry_at=None,
                            speed=0, eta=None, error=str(exc)[:2000],
                        )
        finally:
            with self.lock:
                self.active.pop(job_id, None)
                self.wake.set()
            self._promote_folder(job_id)

    def _record_folder_archive(self, folder: Path, label: str | None) -> None:
        try:
            keys = keys_for_download_folder(folder)
        except OSError:
            return
        if keys:
            self.store.record_archive(keys, label or folder.name)

    def job_folder(self, job_id: str) -> Path:
        """A job's own directory, always confined to the configured download root."""
        job = self.store.get(job_id)
        if job.get("collection_id"):
            name = _collection_folder(job.get("collection_title"), job["collection_id"])
            path = self.config.download_dir / name
            if path.is_symlink():
                path = self.config.download_dir / job_id
            return path
        name = job.get("folder") or job_id
        if not name or name in {".", ".."} or Path(name).name != name or "/" in name or "\\" in name:
            name = job_id
        path = self.config.download_dir / name
        if path.is_symlink():
            path = self.config.download_dir / job_id
        return path

    def _promote_folder(self, job_id: str) -> None:
        """Give finished job folders a human-readable title while keeping them unique."""
        try:
            job = self.store.get(job_id)
        except KeyError:
            return
        if job.get("collection_id"):  # Shared drama folders are stable from the first episode.
            return
        if job["status"] in RUNNING | {"queued"}:
            return
        title = (job.get("title") or "").strip()
        if not title or title == job["url"]:
            return
        current = job.get("folder") or job_id
        if current != job_id:
            return
        friendly = _friendly_folder(title, job_id)
        old = self.config.download_dir / job_id
        new = self.config.download_dir / friendly
        try:
            if not old.is_dir() or old.is_symlink():
                if new.is_dir():  # A crash between rename and persistence.
                    self.store.update(job_id, folder=friendly)
                return
            if new.exists():
                return
            old.rename(new)
        except OSError:
            return  # A finished download is not failed just because its label can't change.
        self.store.update(job_id, folder=friendly)

    def files(self, job_id: str) -> list[dict]:
        job = self.store.get(job_id)
        # Folder promotion can race with a read right after completion.
        entries = []
        for attempt in range(4):
            root = self.job_folder(job_id)
            try:
                entries = sorted(root.iterdir())
                break
            except OSError:
                if attempt == 3:
                    return []
                time.sleep(0.02)
        # A completed job may legitimately be named *.part/*.ytdl/*.tmp. Hide
        # those suffixes only while the job is incomplete.
        if job.get("collection_id") and job.get("episode") and job.get("engine") == "media":
            label = "Track" if collection_kind_for(
                job.get("collection_id"), job.get("collection_kind")
            ) == "youtube-playlist" else "Episode"
            prefix = f"{label} {int(job['episode']):03d}"
            entries = [p for p in entries if p.name.startswith(prefix)]
        return [{"name": p.name, "size": p.stat().st_size} for p in entries
                if p.is_file() and not p.is_symlink() and not p.name.startswith(".")
                and (job["status"] == "completed"
                     or not p.name.endswith((".part", ".ytdl", ".tmp")))]

    def close(self) -> None:
        with self.lock:
            self.stopping.set()
            self.wake.set()
            workers = list(self.active.items())
            for job_id, (stop, _thread) in workers:
                stop.set()
                if self.store.get(job_id)["status"] in RUNNING:
                    self.store.update(job_id, status="paused", speed=0, eta=None)
        if self.scheduler:
            self.scheduler.join(timeout=5)
        for _job_id, (_stop, thread) in workers:
            thread.join(timeout=40)
            if thread.is_alive():
                raise RuntimeError("A download worker did not stop; storage must remain open")
