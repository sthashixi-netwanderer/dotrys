"""Stable source identities used to prevent rediscovery of existing downloads."""

import re
from urllib.parse import parse_qs, urlsplit, urlunsplit

YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"}
TIKTOK_HOST_SUFFIX = "tiktok.com"
YOUTUBE_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{6,20}")
TIKTOK_VIDEO_ID = re.compile(r"\d{6,25}")


def normalize_url(url: str) -> str:
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return url.strip()
    host = (parts.hostname or "").lower()
    port = parts.port
    netloc = host
    if port and not ((parts.scheme == "http" and port == 80) or (parts.scheme == "https" and port == 443)):
        netloc = f"{host}:{port}"
    return urlunsplit((parts.scheme.lower(), netloc, parts.path or "/", parts.query, ""))


def keys_for_url(url: str) -> set[str]:
    keys = {f"url:{normalize_url(url)}"}
    try:
        parts = urlsplit(url)
    except ValueError:
        return keys
    host = (parts.hostname or "").lower()
    path = parts.path or ""
    query = parse_qs(parts.query)

    if host in YOUTUBE_HOSTS:
        video = (query.get("v") or [None])[0]
        if host == "youtu.be" and path.strip("/"):
            video = path.strip("/").split("/")[0]
        if not video:
            match = re.match(r"/(?:shorts|embed|live)/([A-Za-z0-9_-]{6,20})", path)
            video = match.group(1) if match else None
        playlist = (query.get("list") or [None])[0]
        if not playlist:
            browse = re.search(r"/browse/((?:MPREb_|VL)[A-Za-z0-9_-]+)", path)
            playlist = browse.group(1) if browse else None
        if video:
            keys.add(f"youtube:video:{video}")
        if playlist:
            keys.add(f"youtube:playlist:{playlist}")

    if host == TIKTOK_HOST_SUFFIX or host.endswith("." + TIKTOK_HOST_SUFFIX):
        match = re.search(r"/shortdrama/(?:episode/)?(\d{6,25})", path)
        if match:
            keys.update(_collection_keys(match.group(1)))
            keys.add(f"tiktok:drama:{match.group(1)}")
        match = re.search(r"/video/(\d{6,25})", path)
        if match:
            keys.add(f"tiktok:video:{match.group(1)}")

    return keys


def _collection_keys(collection_id: str) -> set[str]:
    """Full collection id plus the 8-digit folder suffix used by older downloads."""
    return {f"collection:{collection_id}", f"collection-suffix:{collection_id[-8:]}"}


def keys_from_ytdlp_archive_line(line: str) -> set[str]:
    """Map a yt-dlp archive line (``youtube <id>``) to discovery identity keys."""
    parts = line.strip().split(None, 1)
    if len(parts) != 2:
        return set()
    extractor, identifier = parts[0].lower(), parts[1].strip()
    if extractor.startswith("youtube") and YOUTUBE_VIDEO_ID.fullmatch(identifier):
        return keys_for_url(f"https://www.youtube.com/watch?v={identifier}")
    if extractor.startswith("tiktok") and TIKTOK_VIDEO_ID.fullmatch(identifier):
        return keys_for_url(f"https://www.tiktok.com/video/{identifier}")
    return set()


def keys_for_job(job: dict) -> set[str]:
    keys = keys_for_url(job.get("url") or "")
    collection = job.get("collection_id")
    if collection:
        keys.update(_collection_keys(collection))
    return keys
