"""Recover downloaded-source history from yt-dlp archives on disk.

Queue history can be cleared (or predate a migration) while downloaded files
remain in the download folder. Discovery windows must still treat those files
as already downloaded, so reconcile the durable archive table with each job
folder's yt-dlp ``.archive.txt`` and collection-folder suffix.
"""

import re
from pathlib import Path

from .identity import keys_from_ytdlp_archive_line

COLLECTION_FOLDER = re.compile(r" \[([A-Za-z0-9_-]{8})\]$")
MAX_ARCHIVE_BYTES = 1024 * 1024
MAX_ARCHIVE_LINES = 5000


def keys_for_download_folder(folder: Path) -> set[str]:
    keys: set[str] = set()
    suffix = COLLECTION_FOLDER.search(folder.name)
    if suffix:
        keys.add(f"collection-suffix:{suffix.group(1)}")
    archive = folder / ".archive.txt"
    try:
        if archive.is_symlink() or not archive.is_file():
            return keys
        with archive.open("r", encoding="utf-8", errors="replace") as handle:
            total = 0
            for number, line in enumerate(handle):
                if number >= MAX_ARCHIVE_LINES or total >= MAX_ARCHIVE_BYTES:
                    break
                total += len(line)
                keys.update(keys_from_ytdlp_archive_line(line))
    except OSError:
        return keys
    return keys


def reconcile_download_history(store, download_dir: Path) -> int:
    """Backfill archive keys for completed downloads missing from queue history."""
    try:
        children = list(download_dir.iterdir())
    except OSError:
        return 0
    added = 0
    for child in children:
        try:
            if child.is_symlink() or not child.is_dir():
                continue
        except OSError:
            continue
        keys = keys_for_download_folder(child)
        if keys:
            before = store.archive_keys()
            if keys - before:
                added += len(keys - before)
            store.record_archive(keys, child.name)
    return added
