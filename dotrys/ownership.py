"""Hold an OS-managed lock for the service lifetime; crashes release it automatically."""

import os
from pathlib import Path


class DataDirectoryLock:
    def __init__(self, root: Path):
        self.root = root
        self.handle = None

    def __enter__(self):
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.handle = (self.root / ".service.lock").open("a+b")
        try:
            if os.name == "nt":
                import msvcrt
                if self.handle.seek(0, 2) == 0:
                    self.handle.write(b"\0")
                    self.handle.flush()
                self.handle.seek(0)
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            self.handle.close()
            self.handle = None
            raise RuntimeError("Dotrys is already running with this data directory") from exc
        return self

    def __exit__(self, *args):
        if self.handle:
            if os.name == "nt":
                import msvcrt
                self.handle.seek(0)
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.handle.fileno(), fcntl.LOCK_UN)
            self.handle.close()
            self.handle = None
