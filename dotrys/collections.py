"""Collection detection for TikTok short dramas and YouTube playlists.

The public short-drama page currently requires a login and yt-dlp has no
short-drama extractor, so the episode list must come from the page's embedded
data. We only trust episode URLs that name the same drama id, and we never
invent episodes: when the page hides the list, the UI says what is needed.

YouTube playlists and albums are detected here and resolved with yt-dlp in
``media.resolve_youtube_collection``.
"""

import re
from collections.abc import Callable
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx

from .config import Config
from .direct import open_response
from .security import validate_public_url

SHORTDRAMA = re.compile(
    r"^https?://(?:www\.|m\.)?tiktok\.com/shortdrama/(?:episode/)?(\d{6,25})(?:/(\d{1,4}))?/?(?:\?.*)?$",
    re.IGNORECASE,
)
EPISODE_BASE = "https://www.tiktok.com/shortdrama/episode/{drama}/{episode}"
DRAMA_API = "https://www.tiktok.com/api/drama/episode/item_list/"
API_PAGE_SIZE = 24
MAX_COLLECTION_ITEMS = 200
MAX_EPISODES = MAX_COLLECTION_ITEMS
MAX_PAGE_BYTES = 8 * 1024 * 1024

YOUTUBE_COLLECTION_HOSTS = {
    "youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com",
}
YOUTUBE_ID = re.compile(r"^[A-Za-z0-9_-]{2,64}$")
YOUTUBE_BROWSE = re.compile(r"^/browse/((?:MPREb_|VL)[A-Za-z0-9_-]+)/?$", re.IGNORECASE)
YOUTUBE_PLAYLIST_PATH = re.compile(r"^/(?:playlist|sets)(?:/|$)", re.IGNORECASE)
COLLECTION_KINDS = {"tiktok-shortdrama", "youtube-playlist"}
COUNT_FIELDS = (
    "episodeCount", "episode_count", "totalEpisode", "total_episode",
    "episodeTotal", "totalEpisodes", "episodesCount",
)


def drama_id(url: str) -> str | None:
    match = SHORTDRAMA.match(url)
    return match.group(1) if match else None


def is_shortdrama(url: str) -> bool:
    return drama_id(url) is not None


def youtube_playlist_id(url: str) -> str | None:
    """The URL's explicit YouTube playlist or album id, when it has a safe one."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    if (parts.hostname or "").lower() not in YOUTUBE_COLLECTION_HOSTS:
        return None
    for value in parse_qs(parts.query).get("list") or []:
        if YOUTUBE_ID.fullmatch(value):
            return value
    browse = YOUTUBE_BROWSE.match(parts.path or "")
    if browse and YOUTUBE_ID.fullmatch(browse.group(1)):
        return browse.group(1)
    return None


def is_youtube_collection(url: str) -> bool:
    """True for YouTube playlist and album links that expand into tracks."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    if (parts.hostname or "").lower() not in YOUTUBE_COLLECTION_HOSTS:
        return False
    if youtube_playlist_id(url):
        return True
    return bool(YOUTUBE_PLAYLIST_PATH.match(parts.path or ""))


def collection_kind_for(collection_id: str | None, kind: str | None = None) -> str | None:
    """Resolve the collection flavour, inferring it for older queued jobs."""
    if kind in COLLECTION_KINDS:
        return kind
    if not collection_id:
        return None
    return "tiktok-shortdrama" if collection_id.isdigit() else "youtube-playlist"


def _normalized(text: str) -> str:
    return text.replace("\\/", "/").replace("\\u002F", "/").replace("\\u002f", "/")


def episode_numbers(text: str, drama: str) -> list[int]:
    found = {
        int(number)
        for number in re.findall(rf"/shortdrama/episode/{re.escape(drama)}/(\d{{1,4}})", _normalized(text))
        if 1 <= int(number) <= MAX_EPISODES
    }
    return sorted(found)


def declared_count(text: str) -> int | None:
    normalized = _normalized(text)
    values = []
    for field in COUNT_FIELDS:
        values.extend(re.findall(rf'"{re.escape(field)}"\s*:\s*"?(\d{{1,4}})', normalized))
    for value in values:
        count = int(value)
        if 1 <= count <= MAX_EPISODES:
            return count
    return None


def cookie_entries(cookie_file: Path | None) -> list[tuple[str, str, str, str]]:
    """(name, value, domain, path) for authorized TikTok cookies only."""
    if not cookie_file:
        return []
    entries = []
    try:
        lines = cookie_file.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    for line in lines:
        if line.startswith("#HttpOnly_"):
            line = line[len("#HttpOnly_"):]
        elif line.startswith("#") or not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) == 7 and "tiktok.com" in parts[0]:
            entries.append((parts[5], parts[6], parts[0].lstrip("."), parts[2]))
    return entries


def cookie_header(cookie_file: Path | None) -> str:
    return "; ".join(f"{name}={value}" for name, value, _domain, _path in cookie_entries(cookie_file))


def browser_cookies(cookie_file: Path | None) -> list[dict]:
    """Playwright-compatible cookies. Values stay in memory and are never logged."""
    if not cookie_file:
        return []
    try:
        lines = cookie_file.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    cookies = []
    for line in lines:
        http_only = line.startswith("#HttpOnly_")
        raw = line[len("#HttpOnly_"):] if http_only else line
        if not raw.strip() or (raw.startswith("#") and not http_only):
            continue
        fields = raw.split("\t")
        if len(fields) != 7 or "tiktok.com" not in fields[0]:
            continue
        try:
            expires = int(float(fields[4]))
        except ValueError:
            expires = -1
        cookies.append({
            "name": fields[5],
            "value": fields[6],
            "domain": fields[0],
            "path": fields[2],
            "secure": fields[3].upper() == "TRUE",
            "expires": expires if expires > 0 else -1,
            "httpOnly": http_only,
        })
    return cookies


def cookie_jar(cookie_file: Path | None) -> httpx.Cookies:
    jar = httpx.Cookies()
    for name, value, domain, cookie_path in cookie_entries(cookie_file):
        jar.set(name, value, domain=domain, path=cookie_path)
    return jar


def episodes_from_api(data: dict) -> tuple[set[int], int | None, str | None, dict[int, str], bool | None]:
    numbers: set[int] = set()
    web_urls: dict[int, str] = {}
    title = None
    free = None
    for item in data.get("itemList") or []:
        drama = item.get("dramaInfo") or {}
        video = drama.get("DramaVideoData") or {}
        number = video.get("EpisodeNumber")
        if isinstance(number, str) and number.isdigit():
            number = int(number)
        if not isinstance(number, int) or not 1 <= number <= MAX_EPISODES:
            continue
        numbers.add(number)
        author = (item.get("author") or {}).get("uniqueId")
        video_id = item.get("id")
        if (isinstance(author, str) and re.fullmatch(r"[A-Za-z0-9._]{1,64}", author)
                and isinstance(video_id, str) and re.fullmatch(r"\d{6,25}", video_id)):
            web_urls[number] = f"https://www.tiktok.com/@{author}/video/{video_id}"
        title = title or drama.get("dramaName")
        if isinstance(drama.get("isLimitedFree"), bool) and free is None:
            free = drama["isLimitedFree"]
    try:
        total = int(data.get("totalEpisodeCount"))
    except (TypeError, ValueError):
        total = None
    if total is not None and not 1 <= total <= MAX_EPISODES:
        total = None
    return numbers, total, title, web_urls, free


def fetch_episode_list(
    drama: str,
    config: Config,
    fetch_json: Callable[[int], dict] | None = None,
) -> dict:
    """Read TikTok's episode API with authorized cookies, following its cursor."""
    headers = {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36 Dotrys/0.1",
        "Accept": "application/json, text/plain, */*",
        "Referer": f"https://www.tiktok.com/shortdrama/episode/{drama}",
    }
    cookie_source = config.effective_cookie_file
    client = httpx.Client(cookies=cookie_jar(cookie_source), timeout=httpx.Timeout(20, connect=10),
                          proxy=config.proxy, trust_env=False, headers=headers)
    try:
        def request(cursor: int) -> dict:
            response = client.get(DRAMA_API, params={
                "aid": "1988", "app_name": "tiktok_web", "device_platform": "web_pc",
                "dramaID": drama, "cursor": str(cursor), "count": str(API_PAGE_SIZE),
            })
            response.raise_for_status()
            data = response.json()
            if data.get("statusCode") not in (0, None):
                raise ValueError("TikTok did not return the episode list")
            return data

        numbers: set[int] = set()
        items: dict[int, str] = {}
        total = None
        title = None
        free = None
        cursor = 0
        seen_cursors = set()
        for _ in range(MAX_EPISODES // API_PAGE_SIZE + 2):
            data = (fetch_json or request)(cursor)
            if data.get("statusCode") not in (0, None):
                raise ValueError("TikTok did not return the episode list")
            page_numbers, page_total, page_title, page_items, page_free = episodes_from_api(data)
            numbers.update(page_numbers)
            items.update(page_items)
            total = page_total or total
            title = title or page_title
            if free is None and page_free is not None:
                free = page_free
            next_cursor = data.get("cursor")
            if not data.get("hasMore") or not data.get("itemList") or next_cursor in (None, cursor, *seen_cursors):
                break
            seen_cursors.add(cursor)
            cursor = int(next_cursor)
        if not numbers:
            raise ValueError("TikTok returned no episodes for this drama")
        return {"numbers": sorted(numbers), "episode_count": total, "title": title,
                "items": items, "free": free}
    finally:
        client.close()


def fetch_page(url: str, config: Config) -> str:
    headers = {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36 Dotrys/0.1",
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.8",
    }
    cookies = cookie_jar(config.effective_cookie_file)
    def validate(target: str) -> str:
        return validate_public_url(target, config.allow_private_network)

    with httpx.Client(timeout=httpx.Timeout(20, connect=10), proxy=config.proxy,
                      trust_env=False, follow_redirects=False, cookies=cookies) as client:
        response = open_response(client, "GET", url, headers, validate)
        try:
            response.raise_for_status()
            content_type = response.headers.get("content-type", "")
            if "html" not in content_type.lower():
                raise ValueError("TikTok returned a non-HTML response")
            data = bytearray()
            for chunk in response.iter_bytes(chunk_size=65536):
                data.extend(chunk)
                if len(data) > MAX_PAGE_BYTES:
                    raise ValueError("TikTok page is too large")
            return bytes(data).decode("utf-8", "replace")
        finally:
            response.close()


def resolve_shortdrama(
    url: str,
    config: Config,
    fetch_html: Callable[[str, Config], str] | None = None,
) -> dict:
    drama = drama_id(url)
    if not drama:
        raise ValueError("Not a TikTok short-drama URL")
    validate_public_url(url, config.allow_private_network)
    api_result = None
    try:
        api_result = fetch_episode_list(drama, config)
    except (httpx.HTTPError, ValueError, OSError):
        api_result = None  # Fall back to whatever the HTML exposes.

    if api_result:
        numbers = api_result["numbers"]
        count = api_result["episode_count"] or len(numbers)
        title = api_result["title"] or f"TikTok short drama {drama}"
        download_urls = api_result.get("items") or {}
    else:
        page = (fetch_html or fetch_page)(url, config)
        numbers = episode_numbers(page, drama)
        count = declared_count(page)
        if count and (not numbers or count > max(numbers)):
            numbers = list(range(1, count + 1))
        title = f"TikTok short drama {drama}"
        download_urls = {}

    entries = [
        {"index": number, "title": f"Episode {number}",
         "url": download_urls.get(number) or EPISODE_BASE.format(drama=drama, episode=number)}
        for number in numbers
    ]
    message = None
    if not entries:
        message = ("TikTok did not expose this drama's episode list. Add authorized TikTok "
                   "cookies in Settings, or paste individual episode links.")
    elif count and len(entries) < count:
        message = f"TikTok listed {len(entries)} of {count} episodes. Refresh your cookies and try again."
    elif api_result and len(download_urls) < len(numbers):
        message = (f"{len(numbers) - len(download_urls)} episode(s) did not expose a direct video URL; "
                   "those downloads may fail.")
    return {
        "engine": "media",
        "title": title,
        "extractor": "TikTok Short Drama",
        "collection": {
            "kind": "tiktok-shortdrama",
            "collection_id": drama,
            "drama_id": drama,
            "entries": entries,
            "episode_count": count,
            "message": message,
        },
    }
