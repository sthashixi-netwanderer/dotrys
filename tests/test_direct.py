import json
import threading

import pytest

from dotrys.direct import DownloadStopped, download_direct


def run_download(source, tmp_path, endpoint="/file", **overrides):
    events = []
    job = {"url": source["url"] + endpoint, "filename": None, "rate_limit": 0, **overrides}
    result = download_direct(job, tmp_path, threading.Event(), events.append, lambda u: u)
    return result, events


@pytest.mark.parametrize("endpoint", ["/file", "/unknown", "/retry", "/truncated", "/redirect"])
def test_download_exact_bytes(http_source, tmp_path, endpoint):
    result, events = run_download(http_source, tmp_path, endpoint)
    assert result.is_file()
    assert result.read_bytes() == http_source["payload"]
    assert result.parent == tmp_path
    assert events[-1]["downloaded"] == len(http_source["payload"])
    assert not (tmp_path / ".transfer.part").exists()


def test_pause_then_resume_uses_range(http_source, tmp_path):
    stop = threading.Event()
    job = {"url": http_source["url"] + "/slow", "rate_limit": 0}

    def progress(event):
        if event.get("downloaded", 0) > 65536:
            stop.set()

    with pytest.raises(DownloadStopped):
        download_direct(job, tmp_path, stop, progress, lambda u: u)
    offset = (tmp_path / ".transfer.part").stat().st_size
    assert 0 < offset < len(http_source["payload"])
    stop.clear()
    result = download_direct(job, tmp_path, stop, lambda e: None, lambda u: u)
    assert result.read_bytes() == http_source["payload"]
    assert any(h.get("Range") == f"bytes={offset}-" for _, h in http_source["requests"])


@pytest.mark.parametrize("endpoint", ["/ignored", "/changed", "/bad-range", "/changed-range", "/range-expired"])
def test_unsafe_resume_restarts(http_source, tmp_path, endpoint):
    url = http_source["url"] + endpoint
    (tmp_path / ".transfer.part").write_bytes(b"bad old data" * 1000)
    (tmp_path / ".transfer.json").write_text(json.dumps({
        "url": url, "validator": '"fixture"', "filename": "result.bin", "total": 2097152,
    }))
    result, _ = run_download(http_source, tmp_path, endpoint)
    assert result.read_bytes() == http_source["payload"]


def test_redirects_are_validated(http_source, tmp_path):
    seen = []

    def validate(url):
        seen.append(url)
        if url.endswith("/file"):
            raise ValueError("Forbidden destination")
        return url

    with pytest.raises(ValueError, match="Forbidden"):
        download_direct({"url": http_source["url"] + "/redirect"}, tmp_path,
                        threading.Event(), lambda e: None, validate)
    assert len(seen) == 2
    assert http_source["counts"]["/file"] == 0


def test_redirect_loop_and_http_error(http_source, tmp_path):
    with pytest.raises(ValueError, match="redirect"):
        run_download(http_source, tmp_path, "/loop")
    with pytest.raises(Exception, match="404"):
        run_download(http_source, tmp_path, "/missing")


def test_custom_filename(http_source, tmp_path):
    result, _ = run_download(http_source, tmp_path, filename="my file.zip")
    assert result.name == "my file.zip"


def test_crash_after_restart_decision_never_mixes_resources(http_source, tmp_path):
    url = http_source["url"] + "/file"
    (tmp_path / ".transfer.part").write_bytes(b"OLD-CONTENT-" * 5000)
    (tmp_path / ".transfer.json").write_text(json.dumps({
        "url": url, "validator": '"old"', "filename": "result.bin", "total": 1,
    }))

    def crash(_event):
        raise RuntimeError("simulated crash after the restart decision")

    with pytest.raises(RuntimeError, match="simulated crash"):
        download_direct({"url": url}, tmp_path, threading.Event(), crash, lambda u: u)
    result = download_direct({"url": url}, tmp_path, threading.Event(), lambda e: None, lambda u: u)
    assert result.read_bytes() == http_source["payload"]


def test_changed_redirect_destination_restarts(http_source, tmp_path):
    http_source["redirect"]["target"] = "/v1"
    stop = threading.Event()

    def progress(event):
        if event.get("downloaded", 0) > 65536:
            stop.set()

    job = {"url": http_source["url"] + "/hop"}
    with pytest.raises(DownloadStopped):
        download_direct(job, tmp_path, stop, progress, lambda u: u)
    assert (tmp_path / ".transfer.part").stat().st_size < len(http_source["payload"])

    http_source["redirect"]["target"] = "/v2"
    stop.clear()
    result = download_direct(job, tmp_path, stop, lambda e: None, lambda u: u)
    assert result.read_bytes() == http_source["payload"][::-1]


def test_unvalidated_partial_is_not_appended(http_source, tmp_path):
    (tmp_path / ".transfer.part").write_bytes(b"old file")
    (tmp_path / ".transfer.json").write_text(json.dumps({"url": http_source["url"] + "/no-validator"}))
    result, _ = run_download(http_source, tmp_path, "/no-validator")
    assert result.read_bytes() == http_source["payload"]
    assert not any("Range" in h for path, h in http_source["requests"])
