"""yt-dlp integration, explicit quality presets, and isolated process lifecycle."""

import json
import os
import queue
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from yt_dlp.extractor import gen_extractor_classes

from .config import Config
from .collections import (
    collection_kind_for,
    is_shortdrama,
    is_youtube_collection,
    resolve_shortdrama,
    youtube_playlist_id,
)
from .direct import DownloadStopped, probe_direct
from .security import safe_filename, validate_public_url


@lru_cache(maxsize=1)
def extractors() -> tuple:
    return tuple(gen_extractor_classes())


def choose_engine(url: str, mode: str) -> str:
    if mode != "auto":
        return mode
    return "media" if any(
        ie.ie_key() != "Generic" and ie.suitable(url) for ie in extractors()
    ) else "file"


# Structured fallback clients attempted only after a failed download retry.
# They all support authenticated cookies and are tried in the listed order.
YOUTUBE_FALLBACK_CLIENTS = (
    ("web_safari", "mweb", "tv_samsung", "tv_downgraded", "web"),
    ("tv", "web_embedded", "web_safari", "mweb", "tv_downgraded"),
)


def _is_youtube_url(url: str) -> bool:
    try:
        host = (urlsplit(url).hostname or "").lower().rstrip(".")
    except ValueError:
        return False
    return host in {"youtube.com", "youtu.be"} or host.endswith((".youtube.com", ".youtu.be"))


def media_options(job: dict, folder: Path, config: Config, attempt: int = 0) -> dict:
    ffmpeg = shutil.which("ffmpeg")
    quality = job.get("quality", "best")
    if quality == "audio" and not ffmpeg:
        raise ValueError("FFmpeg is required for MP3 extraction. Install it and retry.")
    template = "%(title).150B [%(id)s].%(ext)s"
    if job.get("episode"):
        prefix = "Track" if collection_kind_for(
            job.get("collection_id"), job.get("collection_kind")
        ) == "youtube-playlist" else "Episode"
        template = f"{prefix} {int(job['episode']):03d} - " + template
    if job.get("filename"):
        stem = safe_filename(Path(job["filename"]).stem).replace("%", "%%")
        template = stem + " [%(id)s].%(ext)s"
    if quality == "audio":
        selector = "bestaudio/best"
    elif quality == "best":
        selector = "bv*+ba/b" if ffmpeg else "best[vcodec!=none][acodec!=none]/best"
    else:
        # Generic HTML players often omit height. Keep those usable without selecting
        # a known resolution above the requested cap (yt-dlp's ? allows unknowns).
        selector = f"bv*[height<=?{quality}]+ba/b[height<=?{quality}]" if ffmpeg else f"best[height<=?{quality}]"
    options = {
        "format": selector,
        "outtmpl": {"default": str(folder / template)},
        "noplaylist": not job.get("playlist", False),
        "playlistend": 100,
        # noplaylist alone does not unwrap every multi-entry page (e.g. generic
        # HTML players); explicitly cap an opt-out job at the first entry.
        "playlist_items": "1:100" if job.get("playlist", False) else "1",
        "lazy_playlist": True,
        "concurrent_fragment_downloads": 4,
        "retries": 3,
        "fragment_retries": 3,
        "extractor_retries": 3,
        "socket_timeout": 20,
        "continuedl": True,
        "overwrites": False,
        "nopart": False,
        "restrictfilenames": False,
        "windowsfilenames": True,
        "trim_file_name": 210,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "nocheckcertificate": False,
        "allow_unplayable_formats": False,
        "ignoreerrors": False,
        "writesubtitles": job.get("subtitles", False),
        "subtitleslangs": ["all", "-live_chat"],
        "ratelimit": job.get("rate_limit") or None,
        "download_archive": str(folder / ".archive.txt"),
        "cachedir": False,
        "remote_components": [],
    }
    runtimes = {name: {} for name in ("deno", "node") if shutil.which(name)}
    if runtimes:
        options["js_runtimes"] = runtimes
    if ffmpeg:
        options["merge_output_format"] = "mkv"  # codec-compatible; no implicit lossy transcode
    if quality == "audio":
        options["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3",
                                      "preferredquality": "192"}]
    if config.proxy:
        options["proxy"] = config.proxy
    if attempt > 0 and _is_youtube_url(str(job.get("url") or "")):
        index = min(attempt, len(YOUTUBE_FALLBACK_CLIENTS)) - 1
        options["extractor_args"] = {
            "youtube": {"player_client": list(YOUTUBE_FALLBACK_CLIENTS[index])},
        }
    return options


def _terminate(process: subprocess.Popen) -> None:
    """Stop the whole process tree, not just its (possibly already exited) leader."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                       capture_output=True, timeout=5, check=False)
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        process.wait(timeout=3)
    except subprocess.TimeoutExpired:
        pass
    # The leader can exit while a SIGTERM-immune descendant keeps the group
    # alive. Always escalate against the group, even if the leader is gone.
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    if process.poll() is None:
        process.wait(timeout=5)


def worker_command(module: str) -> list[str]:
    """Launch an internal worker as a Python module or as a frozen executable."""
    if getattr(sys, "frozen", False):
        return [sys.executable, "--worker", module]
    return [sys.executable, "-m", f"dotrys.{module}"]


def run_worker(payload: dict, stop: threading.Event, progress: Callable[[dict], None],
               timeout: float | None = None, on_start: Callable[[int], None] | None = None) -> dict:
    process = subprocess.Popen(
        worker_command("media_worker"), stdin=subprocess.PIPE,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
        start_new_session=os.name != "nt",
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
    )
    if on_start is not None:
        on_start(process.pid)
    messages: queue.Queue = queue.Queue(maxsize=256)

    def read_output():
        try:
            for line in process.stdout:
                try:
                    item = json.loads(line)
                    # Slow consumers must not stop cancellation from reaching the process.
                    while True:
                        try:
                            messages.put(item, timeout=0.1)
                            break
                        except queue.Full:
                            if process.poll() is not None or stop.is_set():
                                return
                except ValueError:
                    continue
        finally:
            process.stdout.close()

    reader = threading.Thread(target=read_output, name="dotrys-media-reader", daemon=True)
    reader.start()
    started = time.monotonic()
    result, error = None, None
    try:
        process.stdin.write(json.dumps(payload))
        process.stdin.close()
        while True:
            if stop.is_set():
                raise DownloadStopped()
            if timeout is not None and time.monotonic() - started > timeout:
                raise TimeoutError("Media inspection timed out. Check the URL or try downloading directly.")
            try:
                item = messages.get(timeout=0.1)
            except queue.Empty:
                if process.poll() is not None and not reader.is_alive() and messages.empty():
                    break
                continue
            if item.get("type") == "progress":
                progress(item["data"])
            elif item.get("type") == "result":
                result = item["data"]
            elif item.get("type") == "error":
                error = item["message"]
        if process.returncode or error or result is None:
            raise ValueError(error or "yt-dlp exited without a result. Check the URL and update yt-dlp.")
        return result
    finally:
        _terminate(process)
        reader.join(timeout=3)


def worker_payload(command: str, job: dict, folder: Path, config: Config) -> dict:
    cookie_file = config.effective_cookie_file
    attempt = job.get("auto_retries", 0)
    if not isinstance(attempt, int) or attempt < 0:
        attempt = 0
    return {"command": command, "job": job, "folder": str(folder), "attempt": attempt,
            "config": {"data_dir": str(config.data_dir), "download_dir": str(config.download_dir),
                       "proxy": config.proxy, "cookie_file": str(cookie_file) if cookie_file else None}}


def resolve_youtube_collection(url: str, config: Config) -> dict:
    """Resolve a YouTube playlist or album into individual track entries."""
    validate_public_url(url, config.allow_private_network)
    payload = worker_payload(
        "collection",
        {"url": url, "quality": "best", "playlist": True},
        config.download_dir,
        config,
    )
    result = run_worker(payload, threading.Event(), lambda event: None, timeout=config.probe_timeout)
    entries = result.get("entries") or []
    if not entries:
        raise ValueError("No tracks were found for this playlist or album")
    collection_id = result.get("playlist_id") or youtube_playlist_id(url)
    if not collection_id:
        raise ValueError("Could not identify this YouTube playlist or album")
    count = result.get("playlist_count")
    if not isinstance(count, int) or count < len(entries):
        count = len(entries)
    message = None
    if count > len(entries):
        message = f"Showing the first {len(entries)} of {count} tracks."
    host = ""
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        pass
    extractor = "YouTube Music" if host == "music.youtube.com" else "YouTube"
    return {
        "engine": "media",
        "title": str(result.get("title") or "YouTube playlist")[:500],
        "extractor": extractor,
        "collection": {
            "kind": "youtube-playlist",
            "collection_id": collection_id,
            "entries": entries,
            "episode_count": count,
            "message": message,
        },
    }


def probe(url: str, config: Config, mode: str = "auto", playlist: bool = False) -> dict:
    validate_public_url(url, config.allow_private_network)
    if is_shortdrama(url):
        return resolve_shortdrama(url, config)
    if playlist and is_youtube_collection(url):
        return resolve_youtube_collection(url, config)
    engine = choose_engine(url, mode)
    if engine == "file":
        return probe_direct(url, lambda u: validate_public_url(u, config.allow_private_network), config.proxy)
    payload = worker_payload("probe", {"url": url, "quality": "best", "playlist": playlist},
                             config.download_dir, config)
    return run_worker(payload, threading.Event(), lambda event: None, timeout=config.probe_timeout)
