"""Validated Netscape cookie storage. Contents are secrets and are never returned."""

import os
import re
from datetime import UTC, datetime
from pathlib import Path

from .config import Config

MAX_COOKIE_BYTES = 512 * 1024
MAX_COOKIE_LINES = 5000
DOMAIN = re.compile(r"^[A-Za-z0-9.*_-]{1,253}$")
HEADER = "# Netscape HTTP Cookie File\n# Saved locally by Dotrys. Never share this file.\n\n"


def saved_path(config: Config) -> Path:
    return config.data_dir / "cookies.txt"


def status(config: Config) -> dict:
    if config.cookie_file:
        source, path = "environment", config.cookie_file
    elif saved_path(config).is_file():
        source, path = "saved", saved_path(config)
    else:
        return {"configured": False, "source": None, "size": 0, "updated_at": None, "domains": []}
    try:
        stat = path.stat()
        updated = datetime.fromtimestamp(stat.st_mtime, UTC).isoformat()
        size = stat.st_size
        domains = sorted({
            entry[2].lower()
            for entry in _cookie_entries_lenient(path)
        })[:20]
    except OSError:
        updated, size, domains = None, 0, []
    return {"configured": True, "source": source, "size": size, "updated_at": updated,
            "domains": domains}


def _cookie_entries_lenient(path: Path) -> list[tuple[str, str, str]]:
    """Only domain metadata leaves this function; values stay local."""
    entries = []
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return entries
    for line in lines:
        raw = line[len("#HttpOnly_"):] if line.startswith("#HttpOnly_") else line
        if not raw.strip() or raw.startswith("#"):
            continue
        fields = raw.split("\t")
        if len(fields) == 7:
            entries.append((fields[5], fields[2], fields[0].lstrip(".")))
    return entries


def _cookie_key(line: str) -> tuple[str, str, str] | None:
    raw = line[len("#HttpOnly_"):] if line.startswith("#HttpOnly_") else line
    fields = raw.split("\t")
    if len(fields) != 7:
        return None
    return fields[0].lower(), fields[2], fields[5]


def parse(content: str) -> list[str]:
    if len(content.encode("utf-8")) > MAX_COOKIE_BYTES:
        raise ValueError("Cookie file is too large")
    lines = content.splitlines()
    if len(lines) > MAX_COOKIE_LINES:
        raise ValueError("Cookie file has too many lines")
    valid = []
    for number, line in enumerate(lines, 1):
        if not line.strip() or (line.startswith("#") and not line.startswith("#HttpOnly_")):
            continue
        if any(ord(char) < 32 and char != "\t" for char in line):
            raise ValueError(f"Cookie line {number} contains control characters")
        raw = line[len("#HttpOnly_"):] if line.startswith("#HttpOnly_") else line
        fields = raw.split("\t")
        if len(fields) != 7:
            raise ValueError(f"Cookie line {number} must have 7 tab-separated fields (Netscape format)")
        if not DOMAIN.fullmatch(fields[0].lstrip(".")):
            raise ValueError(f"Cookie line {number} has an invalid domain")
        if not fields[5] or any(char in fields[6] for char in "\r\n"):
            raise ValueError(f"Cookie line {number} has an invalid name or value")
        valid.append(line)
    if not valid:
        raise ValueError("No Netscape cookie entries were found")
    return valid


def save(config: Config, content: str, merge: bool = True) -> dict:
    if config.cookie_file:
        raise ValueError("Cookies are managed by DOTRYS_COOKIE_FILE and cannot be replaced here")
    incoming = parse(content)
    merged: dict[tuple[str, str, str], str] = {}
    target = saved_path(config)
    if merge and target.is_file():
        for line in parse(target.read_text(encoding="utf-8")):
            key = _cookie_key(line)
            if key:
                merged[key] = line
    for line in incoming:
        key = _cookie_key(line)
        if key:
            merged[key] = line
    temporary = target.with_suffix(".txt.tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(HEADER + "\n".join(merged.values()) + "\n")
        os.chmod(temporary, 0o600)
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return status(config)


def remove(config: Config) -> dict:
    if config.cookie_file:
        raise ValueError("Cookies are managed by DOTRYS_COOKIE_FILE; remove that environment setting instead")
    saved_path(config).unlink(missing_ok=True)
    return status(config)
