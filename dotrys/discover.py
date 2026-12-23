"""Discovery windows: TikTok short dramas and free YouTube search results."""

import hashlib
import json
import os
import re
import subprocess
import threading
import time
from collections import OrderedDict

from .collections import drama_id, fetch_episode_list
from .config import Config
from .identity import keys_for_url
from .media import run_worker, worker_command, worker_payload

CONTROL = re.compile(r"[\x00-\x1f\x7f]")
CATALOG_TTL = 10 * 60
CATALOG: dict = {"at": 0.0, "key": None, "items": []}
CATALOG_LOCK = threading.Lock()
THUMBNAIL_LOCK = threading.Lock()
THUMBNAIL_URLS: OrderedDict[str, str] = OrderedDict()
MAX_THUMBNAIL_TOKENS = 1000
CATALOG_MAX = 300


def clean_query(query: str) -> str:
    value = CONTROL.sub(" ", query).strip()
    if len(value) > 200:
        raise ValueError("Search is limited to 200 characters")
    return value


def register_thumbnail(url: str | None) -> str | None:
    """Return a local opaque path. Remote artwork URLs never reach the renderer."""
    if not url or not str(url).startswith(("http://", "https://")):
        return None
    token = hashlib.sha256(str(url).encode()).hexdigest()[:24]
    with THUMBNAIL_LOCK:
        THUMBNAIL_URLS[token] = str(url)
        THUMBNAIL_URLS.move_to_end(token)
        while len(THUMBNAIL_URLS) > MAX_THUMBNAIL_TOKENS:
            THUMBNAIL_URLS.popitem(last=False)
    return f"/api/discover/thumbnail/{token}"


def resolve_thumbnail(token: str) -> str | None:
    with THUMBNAIL_LOCK:
        return THUMBNAIL_URLS.get(token)


def _page(items: list, offset: int, limit: int) -> tuple[list, bool]:
    offset = max(0, min(int(offset), 10_000))
    limit = max(1, min(int(limit), 50))
    chunk = items[offset:offset + limit]
    return chunk, len(items) > offset + limit


def tiktok_dramas(query: str, config: Config, offset: int = 0, limit: int = 12,
                  archived: set[str] | None = None) -> dict:
    archived = archived or set()
    value = clean_query(query)
    drama = drama_id(value) if value.startswith(("http://", "https://")) else value if value.isdigit() else None
    if drama:
        if keys_for_url(f"https://www.tiktok.com/shortdrama/{drama}") & archived:
            return {"dramas": [], "note": "This drama is already in your downloads.",
                    "offset": offset, "next_offset": offset, "has_more": False}
        info = fetch_episode_list(drama, config)
        free = info.get("free")
        card = {
            "id": drama,
            "title": info.get("title") or f"TikTok short drama {drama}",
            "episode_count": info.get("episode_count") or len(info.get("numbers") or []),
            "free": free,
            "url": f"https://www.tiktok.com/shortdrama/{drama}",
            "thumbnail": None,
        }
        if free is False:
            return {"dramas": [], "note": "TikTok marks this drama as not free, so it is hidden.",
                    "offset": offset, "next_offset": offset, "has_more": False}
        dramas = [card] if offset == 0 else []
        return {
            "dramas": dramas,
            "note": None if free is True else "TikTok did not expose whether this drama is free; check before downloading.",
            "offset": offset,
            "next_offset": offset + len(dramas),
            "has_more": False,
        }
    try:
        catalog = browser_catalog(config)
    except ValueError as exc:
        return {"dramas": [], "note": str(exc), "offset": offset, "next_offset": offset, "has_more": False}
    needle = value.lower()
    matches = [
        item for item in catalog
        if item.get("free") is not False
        and not (keys_for_url(item["url"]) & archived)
        and (not needle or needle in item["title"].lower() or needle in item["id"])
    ]
    chunk, has_more = _page(matches, offset, limit)
    dramas = [
        {
            "id": item["id"],
            "title": item["title"],
            "episode_count": item["episode_count"],
            "free": item["free"],
            "url": item["url"],
            "thumbnail": register_thumbnail(item.get("cover")),
        }
        for item in chunk
    ]
    return {
        "dramas": dramas,
        "note": None if dramas or offset else (
            f"No free dramas matched “{value}”. Try another word, or paste a drama link or ID."
            if value else "TikTok returned no free dramas for this session."
        ),
        "offset": offset,
        "has_more": has_more,
        "next_offset": offset + len(chunk),
        "total": len(matches),
    }


def collect_drama_cards(value, found: dict, depth: int = 0) -> None:
    """Extract unique drama cards from any nested TikTok JSON payload."""
    if depth > 12:
        return
    if isinstance(value, dict):
        info = value.get("dramaInfo")
        if isinstance(info, dict):
            _add_card(found, info, info)
        if value.get("dramaID") and value.get("dramaName") and (
            "cover" in value or "numVideos" in value or "isLimitedFree" in value
        ):
            _add_card(found, value, value)
        for child in value.values():
            collect_drama_cards(child, found, depth + 1)
    elif isinstance(value, list):
        for child in value:
            collect_drama_cards(child, found, depth + 1)


def _first_image(value) -> str | None:
    if isinstance(value, str) and value.startswith(("http://", "https://")):
        return value
    if isinstance(value, dict):
        for child in value.values():
            found = _first_image(child)
            if found:
                return found
    if isinstance(value, list):
        for child in value:
            found = _first_image(child)
            if found:
                return found
    return None


def _add_card(found: dict, info: dict, extra: dict) -> None:
    drama = str(info.get("dramaID") or "")
    title = info.get("dramaName")
    if not drama.isdigit() or not isinstance(title, str) or not title.strip():
        return
    count = info.get("numVideos") or extra.get("totalEpisodeCount")
    try:
        count = int(count)
    except (TypeError, ValueError):
        count = 0
    free = info.get("isLimitedFree")
    if not isinstance(free, bool):
        free = extra.get("isLimitedFree") if isinstance(extra.get("isLimitedFree"), bool) else None
    cover = _first_image(info.get("cover")) or _first_image(info.get("zoomCover")) or _first_image(extra.get("cover"))
    existing = found.get(drama)
    card = {
        "id": drama,
        "title": title.strip()[:300],
        "episode_count": count if count > 0 else (existing or {}).get("episode_count", 0),
        "free": free if free is not None else (existing or {}).get("free"),
        "cover": cover or (existing or {}).get("cover"),
        "url": f"https://www.tiktok.com/shortdrama/{drama}",
    }
    found[drama] = card


def _catalog_in_browser(config: Config) -> list[dict]:
    try:
        import playwright  # noqa: F401
    except ImportError as exc:
        raise ValueError(
            "TikTok catalog browsing needs the optional discovery extra: "
            "uv sync --extra discover && playwright install chromium"
        ) from exc
    cookie = config.effective_cookie_file
    if not cookie:
        raise ValueError("Add TikTok cookies in Settings to browse the TikTok short-drama catalog.")
    try:
        process = subprocess.run(
            worker_command("catalog_worker"),
            input=json.dumps({"cookie_file": str(cookie)}),
            text=True,
            capture_output=True,
            timeout=120,
            env=os.environ.copy(),
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError("TikTok catalog browsing timed out. Try again.") from exc
    if process.returncode != 0:
        lines = [line for line in (process.stderr or "").strip().splitlines() if line.strip()]
        raise ValueError((lines[-1] if lines else "TikTok catalog browsing failed.")[:500])
    try:
        items = json.loads(process.stdout)
    except ValueError as exc:
        raise ValueError("TikTok catalog returned invalid data.") from exc
    if not isinstance(items, list):
        raise ValueError("TikTok catalog returned invalid data.")
    return [
        item for item in items
        if isinstance(item, dict) and item.get("id") and isinstance(item.get("title"), str)
    ]


def browser_catalog(config: Config) -> list[dict]:
    cookie = config.effective_cookie_file
    key = (str(cookie), cookie.stat().st_mtime if cookie and cookie.exists() else None)
    with CATALOG_LOCK:
        if CATALOG["items"] and CATALOG["key"] == key and time.monotonic() - CATALOG["at"] < CATALOG_TTL:
            return list(CATALOG["items"])
        items = _catalog_in_browser(config)
        if items:
            CATALOG.update(at=time.monotonic(), key=key, items=items)
        return items


def youtube_search(query: str, config: Config, offset: int = 0, limit: int = 12,
                   runner=None, archived: set[str] | None = None) -> dict:
    archived = archived or set()
    value = clean_query(query)
    if not value:
        raise ValueError("Enter a search term")
    offset = max(0, min(int(offset), 500))
    limit = max(1, min(int(limit), 50))
    fetch_limit = min(offset + limit, 80)
    run = runner or run_worker
    payload = worker_payload("search", {"url": "https://www.youtube.com", "quality": "best"},
                             config.download_dir, config)
    while True:
        request_payload = {**payload, "query": value, "limit": fetch_limit}
        result = run(request_payload, threading.Event(), lambda event: None, timeout=45)
        raw_entries = result.get("entries", [])
        entries = [
            entry for entry in raw_entries
            if not (keys_for_url(entry.get("url") or "") & archived)
        ]
        # yt-dlp search caps at 50. If archived matches consumed most of the
        # fetched window, widen once (bounded) instead of showing an empty page
        # while fresh results still exist.
        if (len(entries) < limit and len(raw_entries) >= fetch_limit
                and fetch_limit < 50):
            fetch_limit = min(max(fetch_limit * 2, offset + limit, 1), 50)
            continue
        break
    videos = []
    for entry in entries[offset:offset + limit]:
        item = dict(entry)
        item["thumbnail"] = register_thumbnail(item.pop("thumbnail", None))
        videos.append(item)
    return {
        "videos": videos,
        "note": result.get("note"),
        "offset": offset,
        "has_more": (
            len(entries) >= offset + limit
            and (len(raw_entries) >= fetch_limit or fetch_limit >= 50)
            and offset + limit < 80
        ),
        "next_offset": offset + len(entries[offset:offset + limit]),
    }
