"""Private subprocess entry point. stdin: one request; stdout: NDJSON events only."""

import io
import json
import math
import os
import re
import signal
import sys
from pathlib import Path
from urllib.parse import urljoin


def _parent_death_guard() -> None:
    """Make an orphaned worker take its whole process group (FFmpeg etc.) with it."""
    if os.name == "nt" or not sys.platform.startswith("linux"):
        return

    def parent_died(_signum, _frame):
        try:
            os.killpg(os.getpgrp(), signal.SIGKILL)
        except OSError:
            pass
        os._exit(1)

    signal.signal(signal.SIGTERM, parent_died)
    try:
        import ctypes
        libc = ctypes.CDLL(None, use_errno=True)
        # PR_SET_PDEATHSIG: the kernel signals this process when its parent dies.
        if libc.prctl(1, signal.SIGTERM, 0, 0, 0) != 0:
            return
    except (OSError, AttributeError):
        return
    if os.getppid() == 1:  # The parent died before the guard was installed.
        parent_died(signal.SIGTERM, None)


def emit(kind: str, **values) -> None:
    print(json.dumps({"type": kind, **values}, ensure_ascii=True, allow_nan=False), flush=True)


class QuietLogger:
    """Keep yt-dlp output off stdout; remember actionable cookie rotation notices."""

    def __init__(self):
        self.cookie_rotation = False

    def debug(self, message):
        pass

    def warning(self, message):
        text = str(message).casefold()
        if "cookies are no longer valid" in text or "cookies have likely been rotated" in text \
                or "cookies are invalid" in text or "been rotated in the browser" in text:
            self.cookie_rotation = True

    def error(self, message):
        pass


_COOKIE_GUIDANCE = re.compile(r"not a bot|sign in to confirm|login required|--cookies", re.I)


def error_message(exc: Exception, logger: QuietLogger | None = None) -> str:
    message = str(exc).strip()
    if getattr(logger, "cookie_rotation", False):
        guidance = (
            "YouTube rotated or invalidated the saved cookies. Open Settings → Cookies "
            "and paste a fresh cookies.txt export from a signed-in browser, then retry."
        )
    elif _COOKIE_GUIDANCE.search(message):
        guidance = (
            "Saved site cookies were included in this attempt. If the check persists, open "
            "Settings → Cookies and paste a fresh cookies.txt export from a signed-in browser."
        )
    else:
        guidance = None
    if guidance:
        base = message[:1600].rstrip()
        message = f"{base}\n\n{guidance}" if base else guidance
    return message[:2000]


def numeric(value):
    return value if isinstance(value, (int, float)) and math.isfinite(value) else None


def collection_result(info: dict) -> dict:
    """Normalize a flat yt-dlp playlist/album page into safe queue entries."""
    entries = []
    for entry in info.get("entries") or []:
        if not entry or entry.get("entries"):
            continue
        title = str(entry.get("title") or "").strip() or "Untitled track"
        identifier = entry.get("id")
        url = entry.get("webpage_url") or entry.get("url")
        if (isinstance(identifier, str) and re.fullmatch(r"[A-Za-z0-9_-]{6,20}", identifier)
                and str(entry.get("ie_key") or "").startswith("Youtube")):
            url = f"https://www.youtube.com/watch?v={identifier}"
        if not url or not str(url).startswith(("http://", "https://")):
            continue
        entries.append({
            "index": len(entries) + 1,
            "title": title[:500],
            "url": str(url)[:4096],
        })
    if not entries:
        raise ValueError("No tracks were found for this playlist or album")
    count = numeric(info.get("playlist_count"))
    return {
        "title": str(info.get("title") or "YouTube playlist")[:500],
        "playlist_id": str(info.get("id") or "")[:100] or None,
        "playlist_count": int(count) if count and count >= len(entries) else len(entries),
        "extractor": info.get("extractor_key"),
        "entries": entries,
    }


def main() -> None:
    _parent_death_guard()
    import yt_dlp

    from .config import Config
    from .media import media_options

    logger = QuietLogger()
    try:
        payload = json.load(sys.stdin)
        job, folder = payload["job"], Path(payload["folder"])
        config_values = payload["config"]
        config = Config(Path(config_values["data_dir"]), Path(config_values["download_dir"]),
                        proxy=config_values.get("proxy"),
                        cookie_file=Path(config_values["cookie_file"]) if config_values.get("cookie_file") else None)
        attempt = payload.get("attempt", 0)
        if not isinstance(attempt, int) or attempt < 0:
            attempt = 0
        options = media_options(job, folder, config, attempt=attempt)
        cookie_file = config.effective_cookie_file
        if cookie_file:
            # yt-dlp persists cookie jars on close. Give each subprocess a private
            # in-memory stream, never a shared or operator-owned writable file.
            try:
                cookie_text = cookie_file.read_text(encoding="utf-8", errors="replace")
            except OSError:
                cookie_text = ""
            if cookie_text:
                options["cookiefile"] = io.StringIO(cookie_text)
        options["logger"] = logger
        if payload["command"] == "probe":
            playlist_mode = bool(job.get("playlist"))
            options.update(skip_download=True, extract_flat="in_playlist", lazy_playlist=False,
                           playlistend=10, playlist_items="1:10",
                           noplaylist=not playlist_mode)
            with yt_dlp.YoutubeDL(options) as ydl:
                info = ydl.extract_info(job["url"], download=False)
            if not info:
                raise ValueError("No downloadable media was found")
            entries = info.get("entries")
            formats = info.get("formats") or []
            emit("result", data={
                "engine": "media", "title": str(info.get("title") or "Untitled media")[:500],
                "duration": numeric(info.get("duration")), "extractor": info.get("extractor_key"),
                "playlist_count": info.get("playlist_count") or (len(entries) if entries else None),
                "formats": [{"id": f.get("format_id"), "ext": f.get("ext"), "height": f.get("height"),
                             "note": f.get("format_note"),
                             "size": numeric(f.get("filesize") or f.get("filesize_approx"))}
                            for f in formats[-40:] if not f.get("has_drm")],
            })
            return

        if payload["command"] == "collection":
            from .collections import MAX_COLLECTION_ITEMS
            limit = MAX_COLLECTION_ITEMS
            options.update(skip_download=True, extract_flat="in_playlist", lazy_playlist=False,
                           playlistend=limit, playlist_items=f"1:{limit}", noplaylist=False)
            with yt_dlp.YoutubeDL(options) as ydl:
                info = ydl.extract_info(job["url"], download=False)
            if not info:
                raise ValueError("No playlist or album was found")
            emit("result", data=collection_result(info))
            return

        if payload["command"] == "search":
            query = str(payload.get("query") or "").strip()
            if not query:
                raise ValueError("Enter a search term")
            limit = max(1, min(int(payload.get("limit") or 20), 50))
            options.update(skip_download=True, extract_flat="in_playlist", playlistend=limit,
                           playlist_items=f"1:{limit}", noplaylist=False)
            with yt_dlp.YoutubeDL(options) as ydl:
                info = ydl.extract_info(f"ytsearch{limit}:{query}", download=False)
            entries = []
            for entry in (info or {}).get("entries") or []:
                if not entry:
                    continue
                availability = str(entry.get("availability") or "")
                if entry.get("is_paid") or availability in {"premium", "subscriber_only", "needs_auth"}:
                    continue
                url = entry.get("webpage_url") or entry.get("url")
                if not url and entry.get("id"):
                    url = f"https://www.youtube.com/watch?v={entry['id']}"
                if not url:
                    continue
                thumbnails = entry.get("thumbnails") or []
                thumb = entry.get("thumbnail") or (thumbnails[-1].get("url") if thumbnails else None)
                entries.append({
                    "title": str(entry.get("title") or "Untitled")[:500],
                    "url": str(url)[:4096],
                    "channel": str(entry.get("channel") or entry.get("uploader") or "")[:200] or None,
                    "duration": numeric(entry.get("duration")),
                    "view_count": numeric(entry.get("view_count")),
                    "thumbnail": str(thumb)[:4096] if thumb else None,
                    "kind": "playlist" if ("list=" in str(url) or "/playlist" in str(url)) else "video",
                })
            emit("result", data={"entries": entries, "note": None if entries else "No free results found."})
            return

        folder.mkdir(parents=True, exist_ok=True)

        def on_progress(event):
            info = event.get("info_dict") or {}
            index = info.get("playlist_index")
            thumbnails = info.get("thumbnails") or []
            thumbnail = info.get("thumbnail") or (thumbnails[-1].get("url") if thumbnails else None)
            data = {
                "status": "processing" if event.get("status") == "finished" else "downloading",
                "title": str(info.get("title") or "Downloading media")[:500],
                "downloaded": numeric(event.get("downloaded_bytes")) or 0,
                "total": numeric(event.get("total_bytes") or event.get("total_bytes_estimate")),
                "speed": numeric(event.get("speed")) or 0, "eta": numeric(event.get("eta")),
                "current_item": f"Playlist item {index} · max 100" if index else None,
            }
            if thumbnail:
                absolute = urljoin(job["url"], str(thumbnail))
                if absolute.startswith(("http://", "https://")):
                    data["thumbnail_url"] = absolute[:4096]
            emit("progress", data=data)

        def on_postprocess(event):
            emit("progress", data={"status": "processing", "speed": 0, "eta": None})

        options.update(progress_hooks=[on_progress], postprocessor_hooks=[on_postprocess])
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(job["url"], download=True)
        if not info:
            raise ValueError("No downloadable media was found")
        if isinstance(info, dict) and "entries" in info:
            entries = list(info.get("entries") or [])
            archive = folder / ".archive.txt"
            if not entries and not (archive.exists() and archive.stat().st_size):
                raise ValueError("The playlist contains no downloadable entries")
            # An entirely archived playlist has no entries left to run but is
            # a successful retry, not an empty source.
        emit("result", data={"title": str(info.get("title") or job["url"])[:500]})
    except Exception as exc:
        emit("error", message=error_message(exc, logger))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
