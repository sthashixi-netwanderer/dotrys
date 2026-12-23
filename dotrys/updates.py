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

import httpx

from .config import Config

TRACKED_PACKAGES = ("yt-dlp", "yt-dlp-ejs")
PYPI_URL = "https://pypi.org/pypi/{package}/json"
VERSION_PATTERN = re.compile(r"^[0-9][0-9A-Za-z.+-]{0,60}$")
USER_AGENT = "Dotrys/0.1 update-check"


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
    ):
        self.config = config
        self.fetch = fetch or fetch_latest
        self.runner = runner or self._run_command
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
            delay = self.interval if not self.state["error"] else min(self.interval, 900)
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
        with self.lock:
            self.state.update(checking=False, checked_at=datetime.now(UTC).isoformat(), latest=latest,
                              error=error)
            self.state["updates"] = [
                {"package": package, "installed": self.state["installed"].get(package),
                 "latest": version}
                for package, version in latest.items()
                if is_newer(version, self.state["installed"].get(package))
            ]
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
