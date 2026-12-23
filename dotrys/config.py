"""Trusted, operator-owned configuration. No request can change filesystem roots."""

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Config:
    data_dir: Path
    download_dir: Path
    allow_private_network: bool = False
    proxy: str | None = None
    cookie_file: Path | None = None
    probe_timeout: float = 45
    dev_origin: str | None = None
    update_check: bool = False
    update_interval: float = 6 * 60 * 60

    @classmethod
    def from_env(cls) -> "Config":
        home = Path.home()
        try:
            update_interval = float(os.environ.get("DOTRYS_UPDATE_INTERVAL", 6 * 60 * 60))
        except ValueError as exc:
            raise ValueError("DOTRYS_UPDATE_INTERVAL must be a number of seconds") from exc
        return cls(
            data_dir=Path(os.environ.get("DOTRYS_DATA_DIR", home / ".local/share/dotrys")).expanduser(),
            download_dir=Path(os.environ.get("DOTRYS_DOWNLOAD_DIR", home / "Downloads/Dotrys")).expanduser(),
            allow_private_network=os.environ.get("DOTRYS_ALLOW_PRIVATE_NETWORK") == "1",
            proxy=os.environ.get("DOTRYS_PROXY") or None,
            cookie_file=Path(os.environ["DOTRYS_COOKIE_FILE"]).expanduser()
            if os.environ.get("DOTRYS_COOKIE_FILE") else None,
            dev_origin=(os.environ.get("DOTRYS_DEV_ORIGIN") or "").rstrip("/") or None,
            update_check=os.environ.get("DOTRYS_DISABLE_UPDATE_CHECK") != "1",
            update_interval=update_interval,
        )

    def prepare(self) -> None:
        if self.update_interval < 60:
            raise ValueError("DOTRYS_UPDATE_INTERVAL must be at least 60 seconds")
        self.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.download_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        if self.cookie_file and not self.cookie_file.is_file():
            raise ValueError("DOTRYS_COOKIE_FILE must point to an existing Netscape cookie file")
        if self.dev_origin:
            parsed = urlsplit(self.dev_origin)
            if parsed.scheme != "http" or parsed.hostname not in {"localhost", "127.0.0.1", "::1"} or parsed.path:
                raise ValueError("DOTRYS_DEV_ORIGIN must be a loopback HTTP origin such as http://127.0.0.1:5173")

    @property
    def effective_cookie_file(self) -> Path | None:
        """Environment cookies win; otherwise use the UI-saved private cookie file."""
        if self.cookie_file:
            return self.cookie_file
        saved = self.data_dir / "cookies.txt"
        return saved if saved.is_file() else None

