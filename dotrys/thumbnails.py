"""Small, validated thumbnail cache. Remote artwork never reaches the renderer directly."""

from collections.abc import Callable
from pathlib import Path

import httpx

from .direct import open_response

ALLOWED_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "image/gif": "gif"}
MEDIA_TYPES = {extension: content_type for content_type, extension in ALLOWED_TYPES.items()}
MAX_BYTES = 5 * 1024 * 1024


def cache_dir(data_dir: Path) -> Path:
    path = data_dir / "thumbnails"
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path


def cached(data_dir: Path, job_id: str) -> tuple[Path, str] | None:
    for extension, media_type in MEDIA_TYPES.items():
        path = data_dir / "thumbnails" / f"{job_id}.{extension}"
        if path.is_file() and not path.is_symlink():
            return path, media_type
    return None


def fetch(url: str, validate: Callable[[str], str], proxy: str | None = None) -> tuple[bytes, str]:
    if not url.startswith(("http://", "https://")):
        raise ValueError("Thumbnail URL must use HTTP or HTTPS")
    with httpx.Client(timeout=httpx.Timeout(15, connect=10), proxy=proxy,
                      trust_env=False, follow_redirects=False) as client:
        response = open_response(client, "GET", url, {"Accept": "image/*", "User-Agent": "Dotrys/0.1"},
                                 validate)
        try:
            response.raise_for_status()
            content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            if content_type not in ALLOWED_TYPES:
                raise ValueError("Thumbnail must be JPEG, PNG, WebP or GIF")
            data = bytearray()
            for chunk in response.iter_bytes(chunk_size=65536):
                data.extend(chunk)
                if len(data) > MAX_BYTES:
                    raise ValueError("Thumbnail is too large")
            if not data:
                raise ValueError("Thumbnail is empty")
            return bytes(data), content_type
        finally:
            response.close()


def save(data_dir: Path, job_id: str, data: bytes, content_type: str) -> tuple[Path, str]:
    extension = ALLOWED_TYPES[content_type]
    target = cache_dir(data_dir) / f"{job_id}.{extension}"
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_bytes(data)
    temporary.replace(target)
    return target, content_type


def remove(data_dir: Path, job_id: str) -> None:
    for path in (data_dir / "thumbnails").glob(f"{job_id}.*"):
        if path.is_file() and not path.is_symlink():
            path.unlink(missing_ok=True)
