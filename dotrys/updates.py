"""Periodic, opt-in update checks for the yt-dlp engine and its EJS helper."""

import copy
import importlib.metadata
import re
import shutil
import subprocess
import sys
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from . import __version__
from .config import Config

TRACKED_PACKAGES = ("yt-dlp", "yt-dlp-ejs")
PYPI_URL = "https://pypi.org/pypi/{package}/json"
APP_REPOSITORY = "sthashixi-netwanderer/dotrys"
APP_RELEASE_URL = f"https://api.github.com/repos/{APP_REPOSITORY}/releases/latest"
VERSION_PATTERN = re.compile(r"^[0-9][0-9A-Za-z.+-]{0,60}$")
APP_TAG_PATTERN = re.compile(r"^v?([0-9][0-9A-Za-z.+-]{0,60})$")
USER_AGENT = f"Dotrys/{__version__} update-check"


def version_key(version: str) -> tuple[int, ...]:
    """Lenient, dependency-free ordering for calendar and semver releases."""
    numbers = tuple(int(part) for part in re.findall(r"\d+", str(version))[:10])
    return numbers + (0,) * (10 - len(numbers))


def is_newer(latest: str, installed: str | None) -> bool:
    if not installed:
        return True
    return version_key(latest) > version_key(installed)


def installed_versions() -> dict[str, str | None]:
    versions: dict[str, str | None] = {}
    for package in TRACKED_PACKAGES:
        try:
            versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            versions[package] = None
    return versions


def fetch_latest(package: str) -> str:
    response = httpx.get(PYPI_URL.format(package=package), timeout=8, follow_redirects=True,
                        headers={"User-Agent": USER_AGENT})
    response.raise_for_status()
    latest = response.json()["info"]["version"]
    if not isinstance(latest, str) or not VERSION_PATTERN.fullmatch(latest):
        raise ValueError("PyPI returned an invalid version")
    return latest


def fetch_latest_release() -> dict[str, Any]:
    """Read the latest published Dotrys desktop release from GitHub."""
    response = httpx.get(
        APP_RELEASE_URL,
        timeout=8,
        follow_redirects=True,
        headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"},
    )
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict):
        raise ValueError("GitHub returned an invalid release")
    tag = data.get("tag_name")
    match = APP_TAG_PATTERN.fullmatch(tag) if isinstance(tag, str) else None
    if not match:
        raise ValueError("GitHub returned an invalid release tag")
    html_url = data.get("html_url")
    if not isinstance(html_url, str) or not html_url.startswith(f"https://github.com/{APP_REPOSITORY}/releases/"):
        html_url = f"https://github.com/{APP_REPOSITORY}/releases/tag/{quote(tag, safe='')}"
    name = data.get("name")
    published_at = data.get("published_at")
    return {
        "version": match.group(1),
        "tag": tag,
        "name": name[:200] if isinstance(name, str) and name.strip() else f"Dotrys {tag}",
        "url": html_url,
        "published_at": published_at if isinstance(published_at, str) else None,
    }


def _uv_project_root() -> Path | None:
    for root in (Path.cwd(), Path(sys.prefix).parent):
        if (root / "pyproject.toml").is_file() and (root / "uv.lock").is_file():
            return root
    return None


def update_commands(project_root: Path | None = None) -> list[list[str]]:
    """Fixed, argument-free commands. A uv project updates its lockfile too."""
    uv = shutil.which("uv")
    root = project_root if project_root is not None else _uv_project_root()
    if uv and root and (root / "uv.lock").is_file():
        return [
            [uv, "lock", "--directory", str(root), "--upgrade-package", "yt-dlp",
             "--upgrade-package", "yt-dlp-ejs"],
            [uv, "sync", "--directory", str(root), "--locked", "--inexact"],
        ]
    packages = ["yt-dlp[default]", "yt-dlp-ejs"]
    if uv:
        return [[uv, "pip", "install", "--python", sys.executable, "--upgrade", *packages]]
    return [[sys.executable, "-m", "pip", "install", "--upgrade", *packages]]


class UpdateChecker:
    def __init__(
        self,
        config: Config,
        *,
        fetch: Callable[[str], str] | None = None,
        runner: Callable[[list[str]], subprocess.CompletedProcess] | None = None,
        installed: dict[str, str | None] | None = None,
        interval: float | None = None,
        current_version: str | None = None,
        app_fetch: Callable[[], dict[str, Any]] | None = None,
    ):
        self.config = config
        self.fetch = fetch or fetch_latest
        self.runner = runner or self._run_command
        # A custom package fetch is usually a test double, so only default to
        # the network release check when production defaults are in use.
        self.app_fetch = app_fetch if app_fetch is not None else (fetch_latest_release if fetch is None else None)
        self.current_version = current_version or __version__
        self.interval = interval if interval is not None else config.update_interval
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None
        self.state: dict[str, Any] = {
            "checked_at": None,
            "installed": installed if installed is not None else installed_versions(),
            "latest": {},
            "updates": [],
            "error": None,
            "checking": False,
            "applying": False,
            "restart_required": False,
            "last_result": None,
            "app": {
                "current": self.current_version,
                "latest": None,
                "available": False,
                "name": None,
                "url": None,
                "published_at": None,
                "checked_at": None,
                "error": None,
            },
        }

    def start(self) -> None:
        if not self.config.update_check or self.thread is not None:
            return
        self.thread = threading.Thread(target=self._loop, name="dotrys-update-check", daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=3)

    def _loop(self) -> None:
        while not self.stop_event.is_set():
            self.check()
            failed = bool(self.state["error"] or self.state["app"]["error"])
            delay = self.interval if not failed else min(self.interval, 900)
            self.stop_event.wait(delay)

    def snapshot(self) -> dict:
        with self.lock:
            return copy.deepcopy(self.state)

    def check(self, force: bool = False) -> dict:
        with self.lock:
            if self.state["checking"]:
                return copy.deepcopy(self.state)
            if not force and self.state["checked_at"] and not self.state["error"]:
                return copy.deepcopy(self.state)
            self.state.update(checking=True, error=None)
        latest: dict[str, str] = {}
        error = None
        try:
            for package in TRACKED_PACKAGES:
                latest[package] = self.fetch(package)
        except Exception as exc:  # Network, HTTP, JSON, or validation failure.
            error = str(exc)[:500] or exc.__class__.__name__
        release: dict[str, Any] | None = None
        release_error = None
        if self.app_fetch is not None:
            try:
                candidate = self.app_fetch()
                version = candidate.get("version")
                url = candidate.get("url")
                if not isinstance(version, str) or not VERSION_PATTERN.fullmatch(version):
                    raise ValueError("GitHub returned an invalid release version")
                if not isinstance(url, str) or not url.startswith(f"https://github.com/{APP_REPOSITORY}/releases/"):
                    raise ValueError("GitHub returned an invalid release URL")
                release = {
                    "version": version,
                    "name": candidate.get("name") if isinstance(candidate.get("name"), str) else f"Dotrys v{version}",
                    "url": url,
                    "published_at": candidate.get("published_at")
                    if isinstance(candidate.get("published_at"), str) else None,
                }
            except Exception as exc:
                release_error = str(exc)[:500] or exc.__class__.__name__
        checked_at = datetime.now(UTC).isoformat()
        with self.lock:
            self.state.update(checking=False, checked_at=checked_at, latest=latest, error=error)
            self.state["updates"] = [
                {"package": package, "installed": self.state["installed"].get(package),
                 "latest": version}
                for package, version in latest.items()
                if is_newer(version, self.state["installed"].get(package))
            ]
            if self.app_fetch is not None:
                app = self.state["app"]
                if release_error is not None:
                    app.update(checked_at=checked_at, error=release_error)
                elif release is not None:
                    app.update(
                        checked_at=checked_at,
                        error=None,
                        latest=release["version"],
                        available=is_newer(release["version"], self.current_version),
                        name=release["name"],
                        url=release["url"],
                        published_at=release["published_at"],
                    )
            return copy.deepcopy(self.state)

    def apply(self) -> dict:
        with self.lock:
            if self.state["applying"]:
                raise ValueError("An update is already running")
            if not self.state["updates"]:
                raise ValueError("No update is available")
            self.state.update(applying=True, error=None, last_result=None)
            commands = update_commands()
        try:
            output = []
            for command in commands:
                result = self.runner(command)
                output.append(((result.stdout or "") + (result.stderr or "")).strip())
                if result.returncode != 0:
                    raise RuntimeError((result.stderr or result.stdout or "The package manager failed")[-1500:])
        except Exception as exc:
            with self.lock:
                self.state.update(applying=False, error=str(exc)[:1500])
            raise
        with self.lock:
            self.state.update(applying=False, restart_required=True,
                              last_result="\n".join(part for part in output if part)[-1500:] or "Updated")
            return copy.deepcopy(self.state)

    @staticmethod
    def _run_command(command: list[str]) -> subprocess.CompletedProcess:
        return subprocess.run(command, capture_output=True, text=True, timeout=300, check=False)
