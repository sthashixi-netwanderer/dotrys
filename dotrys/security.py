"""Input hygiene, local-service protection helpers, and filename containment."""

import ipaddress
import re
import socket
from pathlib import Path
from urllib.parse import urlsplit


def validate_url(value: str) -> str:
    value = value.strip()
    if any(ord(char) < 32 or ord(char) == 127 for char in value) or "\\" in value:
        raise ValueError("URL must not contain control characters or backslashes")
    try:
        parts = urlsplit(value)
        if parts.scheme not in {"http", "https"} or not parts.hostname or parts.port == 0:
            raise ValueError("Enter a complete HTTP or HTTPS URL")
        if parts.username is not None or parts.password is not None:
            raise ValueError("URL credentials are not supported; use operator cookie configuration")
        parts.hostname.encode("idna")
        if any(char.isspace() for char in parts.netloc) or "%" in parts.hostname:
            raise ValueError("Invalid URL hostname")
    except (ValueError, UnicodeError) as exc:
        raise ValueError(str(exc)) from exc
    return value


def validate_public_url(value: str, allow_private: bool = False) -> str:
    value = validate_url(value)
    if allow_private:
        return value
    parts = urlsplit(value)
    try:
        addresses = socket.getaddrinfo(parts.hostname, parts.port or 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError("Could not resolve the download hostname") from exc
    if not addresses or any(
        not ipaddress.ip_address(item[4][0]).is_global for item in addresses
    ):
        raise ValueError("Only public internet destinations are allowed")
    return value


def safe_filename(value: str) -> str:
    # Only the last path component is ever a filename; this also keeps
    # Content-Disposition paths from leaking traversal artifacts into names.
    value = value.replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r'[\x00-\x1f\x7f<>:"/\\|?*]', "_", value).strip(" .")
    if not name:
        return "download"
    if name.split(".")[0].upper() in {"CON", "PRN", "AUX", "NUL", *(
        f"{prefix}{number}" for prefix in ("COM", "LPT") for number in range(1, 10)
    )}:
        name = "_" + name
    suffix = Path(name).suffix[:20]
    if len(name.encode("utf-8")) > 200:
        stem = name[:-len(suffix)] if suffix else name
        name = stem.encode("utf-8")[:200 - len(suffix.encode())].decode("utf-8", "ignore") + suffix
    return name


def contained_file(root: Path, name: str) -> Path:
    path = (root / name).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file() or path.is_symlink():
        raise ValueError("File is not available")
    return path
