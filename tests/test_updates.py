import subprocess
import sys

import httpx
import pytest

import dotrys.updates as updates_module
from dotrys.config import Config
from dotrys.updates import UpdateChecker, fetch_latest, is_newer, update_commands, version_key


def test_version_ordering():
    assert version_key("2026.12.12") > version_key("2026.12.1")
    assert is_newer("0.9.0", "0.8.2")
    assert not is_newer("0.9.0", "0.9.0")
    assert is_newer("1.0", None)


def test_detects_updates_and_applies_through_fixed_command(tmp_path, monkeypatch):
    commands = []

    def runner(command):
        commands.append(command)
        return subprocess.CompletedProcess(command, 0, "installed", "")

    monkeypatch.setattr(updates_module, "update_commands", lambda: [["fake-updater", "yt-dlp[default]", "yt-dlp-ejs"]])
    checker = UpdateChecker(
        Config(tmp_path, tmp_path),
        fetch=lambda package: {"yt-dlp": "9999.1.1", "yt-dlp-ejs": "99.0.0"}[package],
        installed={"yt-dlp": "1.0", "yt-dlp-ejs": "1.0"},
        runner=runner,
    )
    state = checker.check(force=True)
    assert {item["package"] for item in state["updates"]} == {"yt-dlp", "yt-dlp-ejs"}
    assert state["checked_at"]
    applied = checker.apply()
    assert applied["restart_required"] is True
    assert applied["applying"] is False
    assert commands == [["fake-updater", "yt-dlp[default]", "yt-dlp-ejs"]]


def test_update_commands_handle_uv_projects_and_pip(tmp_path, monkeypatch):
    (tmp_path / "pyproject.toml").write_text("")
    (tmp_path / "uv.lock").write_text("")
    monkeypatch.setattr(updates_module.shutil, "which", lambda name: "/usr/bin/uv")
    project = update_commands(tmp_path)
    assert project[0][:4] == ["/usr/bin/uv", "lock", "--directory", str(tmp_path)]
    assert project[1][:5] == ["/usr/bin/uv", "sync", "--directory", str(tmp_path), "--locked"]
    monkeypatch.setattr(updates_module.shutil, "which", lambda name: None)
    fallback = update_commands(tmp_path)
    assert fallback == [[sys.executable, "-m", "pip", "install", "--upgrade",
                         "yt-dlp[default]", "yt-dlp-ejs"]]


def test_no_update_means_apply_is_rejected(tmp_path):
    checker = UpdateChecker(
        Config(tmp_path, tmp_path),
        fetch=lambda package: {"yt-dlp": "2.0", "yt-dlp-ejs": "2.0"}[package],
        installed={"yt-dlp": "2.0", "yt-dlp-ejs": "2.0"},
    )
    assert checker.check(force=True)["updates"] == []
    with pytest.raises(ValueError, match="No update"):
        checker.apply()


def test_check_failure_is_reported_not_raised(tmp_path):
    def offline(_package):
        raise RuntimeError("network unavailable")

    state = UpdateChecker(Config(tmp_path, tmp_path), fetch=offline).check(force=True)
    assert state["checking"] is False
    assert "network unavailable" in state["error"]
    assert state["updates"] == []


def test_a_failed_check_retries_on_the_next_periodic_check(tmp_path):
    attempts = []

    def fetch(package):
        attempts.append(package)
        if len(attempts) == 1:
            raise RuntimeError("offline")
        return "9999"

    checker = UpdateChecker(
        Config(tmp_path, tmp_path), fetch=fetch, installed={"yt-dlp": "1", "yt-dlp-ejs": "1"}
    )
    checker.check()
    assert checker.snapshot()["error"]
    # A successful check is cached; a failed one must not suppress retries.
    assert checker.check()["updates"]
    assert len(attempts) == 3


def test_apply_failure_is_recorded(tmp_path):
    checker = UpdateChecker(
        Config(tmp_path, tmp_path),
        fetch=lambda package: {"yt-dlp": "9999", "yt-dlp-ejs": "9999"}[package],
        installed={"yt-dlp": "1", "yt-dlp-ejs": "1"},
        runner=lambda command: subprocess.CompletedProcess(command, 1, "", "permission denied"),
    )
    checker.check(force=True)
    with pytest.raises(RuntimeError, match="permission denied"):
        checker.apply()
    state = checker.snapshot()
    assert state["applying"] is False
    assert state["restart_required"] is False
    assert "permission denied" in state["error"]


def test_pypi_response_is_validated(monkeypatch):
    def response(version):
        return httpx.Response(
            200,
            json={"info": {"version": version}},
            request=httpx.Request("GET", "https://pypi.org/pypi/yt-dlp/json"),
        )

    monkeypatch.setattr(updates_module.httpx, "get", lambda *args, **kwargs: response("2026.12.12"))
    assert fetch_latest("yt-dlp") == "2026.12.12"
    monkeypatch.setattr(updates_module.httpx, "get", lambda *args, **kwargs: response("<script>"))
    with pytest.raises(ValueError, match="invalid version"):
        fetch_latest("yt-dlp")
