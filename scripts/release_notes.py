#!/usr/bin/env python3
"""Generate short release notes referencing the main bundled packages."""

import json
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Main packages shown in release notes. Keep this list short; add a package only
# when it is part of the engine or desktop runtime users care about.
NODE_PACKAGES = (
    "electron",
    "electron-builder",
    "react",
    "react-dom",
    "vite",
    "typescript",
    "tailwindcss",
    "radix-ui",
)


def package_name(spec: str) -> str:
    return re.split(r"[\[<>=!~ ]", spec, maxsplit=1)[0].strip()


def app_version() -> str:
    manifest = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    version = str(manifest.get("version", "")).strip()
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    python_version = str(pyproject.get("project", {}).get("version", "")).strip()
    lock = json.loads((ROOT / "package-lock.json").read_text(encoding="utf-8"))
    npm_lock_version = str(lock.get("version", "")).strip()
    npm_root_version = str(lock.get("packages", {}).get("", {}).get("version", "")).strip()
    uv_lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    uv_version = next(
        (
            str(item.get("version", "")).strip()
            for item in uv_lock.get("package", [])
            if item.get("name") == "dotrys"
        ),
        "",
    )
    init_text = (ROOT / "dotrys" / "__init__.py").read_text(encoding="utf-8")
    init_match = re.search(r'^__version__\s*=\s*"([^"]+)"', init_text, re.MULTILINE)
    init_version = init_match.group(1).strip() if init_match else ""
    versions = {
        "package.json": version,
        "pyproject.toml": python_version,
        "dotrys/__init__.py": init_version,
        "package-lock.json": npm_lock_version,
        'package-lock.json packages[""]': npm_root_version,
        "uv.lock": uv_version,
    }
    if not version or any(value != version for value in versions.values()):
        details = ", ".join(f"{path}={value or 'missing'}" for path, value in versions.items())
        raise SystemExit(f"App versions do not match: {details}")
    return version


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
    lock = json.loads((ROOT / "package-lock.json").read_text(encoding="utf-8"))
    packages = lock.get("packages", {})
    result = []
    for name in NODE_PACKAGES:
        version = packages.get(f"node_modules/{name}", {}).get("version", "")
        if version:
            result.append((name, version))
    return result


def format_packages(packages: list[tuple[str, str]]) -> str:
    return " · ".join(f"`{name}` {version}" if version else f"`{name}`" for name, version in packages)


def render(tag: str) -> str:
    version = app_version()
    label = tag or f"v{version}"
    if label.startswith("v") and label != f"v{version}":
        raise SystemExit(f"Release tag {label} does not match app version v{version}")
    lines = [
        f"# Dotrys {label}",
        "",
        "Standalone desktop builds for Arch Linux (pacman + AppImage), "
        "Debian/Ubuntu (deb), Fedora/RHEL (rpm), Windows (NSIS installer), and "
        "macOS (DMG/ZIP, x64 and arm64). The Python engine is bundled, so Python "
        "is not required on the destination machine.",
        "",
        f"**Engine:** {format_packages(python_packages())}",
        "",
        f"**Desktop:** {format_packages(node_packages())}",
        "",
        "FFmpeg and a Node.js/Deno runtime remain optional external tools for "
        "merging, MP3 extraction and some extractors.",
        "",
        "## Install",
        "",
        "- **Arch:** `sudo pacman -U Dotrys-*.pacman` (or run the `.AppImage`)",
        "- **Debian/Ubuntu:** `sudo apt install ./Dotrys-*.deb`",
        "- **Fedora/RHEL:** `sudo dnf install ./Dotrys-*.rpm`",
        "- **Windows:** run the `.exe` installer; the desktop shortcut is created on first run",
        "- **macOS:** drag Dotrys from the `.dmg` to Applications (ad-hoc signed)",
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    print(render(sys.argv[1] if len(sys.argv) > 1 else ""), end="")
