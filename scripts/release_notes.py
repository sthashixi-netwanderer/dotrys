#!/usr/bin/env python3
"""Generate release notes that reference the project's locked packages."""

import json
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def package_name(spec: str) -> str:
    return re.split(r"[\[<>=!~ ]", spec, maxsplit=1)[0].strip()


def python_packages() -> list[tuple[str, str]]:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    dependencies = project.get("project", {}).get("dependencies", [])
    names = [package_name(item) for item in dependencies]
    if "yt-dlp" in names and "yt-dlp-ejs" not in names:
        names.append("yt-dlp-ejs")
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    versions = {item["name"].lower(): item.get("version", "") for item in lock.get("package", [])}
    return [(name, versions.get(name.lower(), "")) for name in names]


def node_packages() -> list[tuple[str, str]]:
    manifest = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    names: list[str] = []
    for group in ("dependencies", "devDependencies"):
        for name in manifest.get(group, {}):
            if name not in names:
                names.append(name)
    lock = json.loads((ROOT / "package-lock.json").read_text(encoding="utf-8"))
    packages = lock.get("packages", {})
    versions = {}
    for name in names:
        versions[name] = packages.get(f"node_modules/{name}", {}).get("version", "")
    return [(name, versions.get(name, "")) for name in names]


def render(tag: str) -> str:
    lines = [
        f"# Dotrys {tag}",
        "",
        "Standalone desktop builds for Arch Linux (pacman), Debian/Ubuntu (deb), "
        "Fedora/RHEL (rpm), AppImage, Windows (NSIS installer), and macOS (DMG/ZIP, "
        "x64 and arm64). The Python engine is bundled into each app, so Python is "
        "not required on the destination machine.",
        "",
        "## Bundled and build packages",
        "",
        "### Python engine",
        "",
        "| Package | Locked version |",
        "| --- | --- |",
    ]
    for name, version in python_packages():
        lines.append(f"| `{name}` | {version or 'declared in pyproject.toml'} |")
    lines += [
        "",
        "### Desktop and renderer",
        "",
        "| Package | Locked version |",
        "| --- | --- |",
    ]
    for name, version in node_packages():
        lines.append(f"| `{name}` | {version or 'declared in package.json'} |")
    lines += [
        "",
        "FFmpeg and a Node.js/Deno JavaScript runtime are optional external tools "
        "used by yt-dlp for merging, MP3 extraction, and some extractors. The app "
        "detects them on PATH and shows their status in Settings → Engine health.",
        "",
        "## Install notes",
        "",
        "- **Arch Linux:** `sudo pacman -U Dotrys-*.pacman`",
        "- **Debian/Ubuntu:** `sudo apt install ./Dotrys-*.deb`",
        "- **Fedora/RHEL:** `sudo dnf install ./Dotrys-*.rpm`",
        "- **Linux portable:** make the `.AppImage` executable and run it.",
        "- **Windows:** run the NSIS installer. A desktop shortcut is created on "
        "install and also ensured on the app's first run.",
        "- **macOS:** open the `.dmg`, drag Dotrys to Applications. Builds are "
        "ad-hoc signed; right-click → Open on first launch if Gatekeeper warns.",
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    print(render(sys.argv[1] if len(sys.argv) > 1 else "latest"), end="")
