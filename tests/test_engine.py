import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime, timedelta

import pytest

from dotrys.config import Config
from dotrys.manager import Manager
from dotrys.media import (_terminate, choose_engine, media_options, probe,
                          run_worker, worker_payload)
from dotrys.models import JobRequest
from dotrys.store import Store


def wait_for(store, job_id, statuses, timeout=20):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job = store.get(job_id)
        if job["status"] in statuses:
            return job
        time.sleep(0.04)
    raise AssertionError(f"Timed out waiting for {statuses}: {store.get(job_id)}")


def settled_job_folder(manager, job_id, timeout=5):
    """Wait out post-completion folder promotion before reading files."""
    deadline = time.monotonic() + timeout
    folder = manager.job_folder(job_id)
    while folder.name == job_id and time.monotonic() < deadline:
        time.sleep(0.03)
        folder = manager.job_folder(job_id)
    return folder


def test_engine_routing():
    assert choose_engine("https://www.youtube.com/shorts/abcdefghijk", "auto") == "media"
    assert choose_engine("https://www.tiktok.com/@someone/video/1234567890123456789", "auto") == "media"
    assert choose_engine("https://example.com/file.zip", "auto") == "file"
    assert choose_engine("https://example.com/watch", "media") == "media"
    assert choose_engine("https://www.youtube.com/watch?v=abcdefghijk", "file") == "file"


def test_media_options_are_bounded_and_safe(tmp_path):
    config = Config(tmp_path / "data", tmp_path / "downloads")
    job = JobRequest(url="https://example.com/watch", mode="media", quality="720",
                     playlist=True, subtitles=True, rate_limit=10000).model_dump()
    options = media_options(job, tmp_path, config)
    assert options["playlistend"] == 100
    assert options["noplaylist"] is False
    assert options["ratelimit"] == 10000
    assert options["writesubtitles"] is True
    assert "720" in options["format"]
    assert options["concurrent_fragment_downloads"] == 4
    assert options["nocheckcertificate"] is False
    assert options["allow_unplayable_formats"] is False
    assert str(tmp_path) in options["outtmpl"]["default"]
    options = media_options({**job, "quality": "audio"}, tmp_path, config)
    if shutil.which("ffmpeg"):
        assert options["postprocessors"][0]["preferredcodec"] == "mp3"


def test_audio_requires_ffmpeg(tmp_path, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(ValueError, match="FFmpeg"):
        media_options({"quality": "audio"}, tmp_path, Config(tmp_path, tmp_path))
    options = media_options({"quality": "best"}, tmp_path, Config(tmp_path, tmp_path))
    assert "+" not in options["format"]


@pytest.fixture
def engine(tmp_path):
    config = Config(tmp_path / "data", tmp_path / "downloads", allow_private_network=True)
    config.prepare()
    store = Store(config.data_dir / "queue.db")
    manager = Manager(store, config)
    manager.start()
    yield manager, store, config
    manager.close()
    store.close()


def test_scheduler_downloads_and_persists(http_source, engine):
    manager, store, config = engine
    job = manager.submit(JobRequest(url=http_source["url"] + "/file"))
    done = wait_for(store, job["id"], {"completed", "failed"})
    assert done["status"] == "completed", done["error"]
    assert done["engine"] == "file"
    files = list(settled_job_folder(manager, job["id"]).glob("*.bin"))
    assert files[0].read_bytes() == http_source["payload"]


def test_concurrency_pause_resume_cancel_and_future_schedule(http_source, engine):
    manager, store, config = engine
    store.set_settings({"max_concurrent": 1, "rate_limit": 0})
    a = manager.submit(JobRequest(url=http_source["url"] + "/slow"))
    wait_for(store, a["id"], {"downloading"})
    b = manager.submit(JobRequest(url=http_source["url"] + "/slow"))
    time.sleep(0.12)
    assert store.get(b["id"])["status"] == "queued"
    manager.action(a["id"], "pause")
    assert store.get(a["id"])["status"] == "paused"
    manager.action(a["id"], "resume")  # exercise a resume before the old worker has exited
    manager.action(a["id"], "cancel")
    assert store.get(a["id"])["status"] == "cancelled"
    done = wait_for(store, b["id"], {"completed", "failed"})
    assert done["status"] == "completed", done["error"]
    time.sleep(0.1)
    assert store.get(a["id"])["status"] == "cancelled"
    future = manager.submit(JobRequest(url=http_source["url"] + "/file",
                            scheduled_at=datetime.now(UTC) + timedelta(hours=1)))
    time.sleep(0.2)
    assert store.get(future["id"])["status"] == "queued"


def test_close_pauses_inflight_jobs(http_source, engine):
    manager, store, config = engine
    job = manager.submit(JobRequest(url=http_source["url"] + "/slow", rate_limit=10000))
    wait_for(store, job["id"], {"downloading"})
    manager.close()
    assert store.get(job["id"])["status"] == "paused"
    assert not any(t.name.startswith("dotrys-job-") for t in threading.enumerate())


def test_probe_reports_playlist_entries(http_source, engine):
    if not http_source["video"].exists():
        pytest.skip("FFmpeg is needed for media fixtures")
    _manager, _store, config = engine
    info = probe(http_source["url"] + "/playlist", config, mode="media", playlist=True)
    assert info["engine"] == "media"
    assert info["playlist_count"] == 2


def test_probe_and_real_ytdlp_download(http_source, engine):
    if not http_source["video"].exists():
        pytest.skip("FFmpeg is needed to generate the media fixture")
    manager, store, config = engine
    info = probe(http_source["url"] + "/watch", config, mode="media")
    assert info["engine"] == "media"
    assert "fixture" in info["title"].lower()
    assert info["formats"]
    job = manager.submit(JobRequest(url=http_source["url"] + "/watch", mode="media"))
    done = wait_for(store, job["id"], {"completed", "failed"}, timeout=30)
    assert done["status"] == "completed", done["error"]
    assert done["thumbnail_url"] == http_source["url"] + "/thumb.png"
    files = list(settled_job_folder(manager, job["id"]).glob("*.mp4"))
    assert len(files) == 1
    assert files[0].read_bytes() == http_source["video"].read_bytes()


def test_failed_job_can_retry(http_source, engine):
    manager, store, config = engine
    job = manager.submit(JobRequest(url=http_source["url"] + "/missing"))
    failed = wait_for(store, job["id"], {"failed"})
    assert "404" in failed["error"]
    assert failed["auto_retries"] == 0
    manager.action(job["id"], "retry")
    assert wait_for(store, job["id"], {"failed"})["error"]


def test_transient_direct_failure_retries_automatically(http_source, engine, monkeypatch):
    manager, store, _config = engine
    monkeypatch.setattr("dotrys.manager.AUTO_RETRY_DELAYS", (0.02, 0.02))
    job = manager.submit(JobRequest(url=http_source["url"] + "/flaky"))
    done = wait_for(store, job["id"], {"completed", "failed"}, timeout=20)
    assert done["status"] == "completed", done["error"]
    assert done["auto_retries"] == 1
    assert http_source["counts"]["/flaky"] == 5
    assert (settled_job_folder(manager, job["id"]) / "flaky").read_bytes() == http_source["payload"]


def test_automatic_retries_are_bounded(http_source, engine, monkeypatch):
    import httpx

    manager, store, _config = engine
    calls = []

    def failing(*_args, **_kwargs):
        calls.append(1)
        raise httpx.ConnectError("connection reset")

    monkeypatch.setattr("dotrys.manager.download_direct", failing)
    monkeypatch.setattr("dotrys.manager.AUTO_RETRY_DELAYS", (0.02, 0.02))
    job = manager.submit(JobRequest(url=http_source["url"] + "/file"))
    failed = wait_for(store, job["id"], {"failed"}, timeout=20)
    assert len(calls) == 3
    assert failed["auto_retries"] == 2
    assert "connection reset" in failed["error"]


def test_cancel_stops_auto_retry_before_next_attempt(http_source, engine, monkeypatch):
    import httpx

    manager, store, _config = engine
    calls = []

    def failing(*_args, **_kwargs):
        calls.append(1)
        raise httpx.ConnectError("connection reset")

    monkeypatch.setattr("dotrys.manager.download_direct", failing)
    monkeypatch.setattr("dotrys.manager.AUTO_RETRY_DELAYS", (0.3, 0.3))
    job = manager.submit(JobRequest(url=http_source["url"] + "/file"))
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        current = store.get(job["id"])
        if current["status"] == "queued" and current.get("retry_at"):
            break
        time.sleep(0.02)
    else:
        raise AssertionError(f"Job never entered automatic retry: {store.get(job['id'])}")
    manager.action(job["id"], "cancel")
    time.sleep(0.45)
    assert store.get(job["id"])["status"] == "cancelled"
    assert len(calls) == 1


def test_bot_check_retries_automatically_with_fallback_clients(tmp_path, monkeypatch):
    config = Config(tmp_path / "data", tmp_path / "downloads", allow_private_network=True)
    config.prepare()
    store = Store(config.data_dir / "queue.db")
    manager = Manager(store, config)
    attempts = []

    def fake_worker(payload, stop, progress, timeout=None, on_start=None):
        attempts.append(payload)
        if len(attempts) == 1:
            raise ValueError(
                "ERROR: [youtube] abcdefghijk: Sign in to confirm you’re not a bot. "
                "Use --cookies-from-browser or --cookies for the authentication."
            )
        return {"title": "Recovered video"}

    monkeypatch.setattr("dotrys.manager.run_worker", fake_worker)
    monkeypatch.setattr("dotrys.manager.AUTO_RETRY_DELAYS", (0.02, 0.02))
    manager.start()
    try:
        job = manager.submit(JobRequest(
            url="https://www.youtube.com/watch?v=abcdefghijk", mode="media",
        ))
        done = wait_for(store, job["id"], {"completed", "failed"}, timeout=20)
        assert done["status"] == "completed", done["error"]
        assert done["auto_retries"] == 1
        assert [payload.get("attempt") for payload in attempts] == [0, 1]
        retry_job = attempts[1]["job"]
        retry_options = media_options(
            retry_job, config.download_dir, config, attempt=attempts[1]["attempt"],
        )
        clients = retry_options["extractor_args"]["youtube"]["player_client"]
        assert clients and len(clients) <= 5
    finally:
        manager.close()
        store.close()


def test_retry_reads_fresh_saved_cookies_after_bot_check(http_source, tmp_path, monkeypatch):
    if not http_source["video"].exists():
        pytest.skip("FFmpeg is needed for media fixtures")
    from dotrys import manager as manager_module

    data = tmp_path / "data"
    data.mkdir()
    cookie = data / "cookies.txt"
    cookie.write_text(
        "# Netscape HTTP Cookie File\n127.0.0.1\tFALSE\t/\tFALSE\t0\tdotrys_stale\told\n"
    )
    config = Config(data, tmp_path / "downloads", allow_private_network=True)
    config.prepare()
    store = Store(data / "queue.db")
    manager = Manager(store, config)
    real_run_worker = manager_module.run_worker
    calls = []

    def fake_worker(payload, stop, progress, timeout=None, on_start=None):
        calls.append(payload)
        if len(calls) == 1:
            cookie.write_text(
                "# Netscape HTTP Cookie File\n127.0.0.1\tFALSE\t/\tFALSE\t0\tdotrys_fresh\tnew\n"
            )
            raise ValueError(
                "ERROR: [youtube] abcdefghijk: Sign in to confirm you’re not a bot. "
                "Use --cookies-from-browser or --cookies for the authentication."
            )
        return real_run_worker(payload, stop, progress, timeout, on_start)

    monkeypatch.setattr("dotrys.manager.run_worker", fake_worker)
    monkeypatch.setattr("dotrys.manager.AUTO_RETRY_DELAYS", (0.02, 0.02))
    manager.start()
    try:
        job = manager.submit(JobRequest(url=http_source["url"] + "/watch", mode="media"))
        done = wait_for(store, job["id"], {"completed", "failed"}, timeout=30)
        assert done["status"] == "completed", done["error"]
        assert len(calls) == 2
        assert [payload.get("attempt") for payload in calls] == [0, 1]
        headers = [value for path, value in http_source["requests"] if path == "/watch"]
        assert any("dotrys_fresh=new" in header.get("Cookie", "") for header in headers)
    finally:
        manager.close()
        store.close()


def test_private_urls_rejected_without_optin(tmp_path, http_source):
    config = Config(tmp_path, tmp_path / "downloads")
    store = Store(tmp_path / "queue.db")
    manager = Manager(store, config)
    with pytest.raises(ValueError, match="public"):
        manager.submit(JobRequest(url=http_source["url"] + "/file"))
    store.close()


def test_media_probe_timeout_cleans_up_worker(http_source, tmp_path):
    config = Config(tmp_path, tmp_path, allow_private_network=True, probe_timeout=0.15)
    start = time.monotonic()
    with pytest.raises(TimeoutError, match="timed out"):
        probe(http_source["url"] + "/hang", config, mode="media")
    assert time.monotonic() - start < 5
    assert not any(t.name == "dotrys-media-reader" for t in threading.enumerate())


@pytest.mark.parametrize("quality", ["audio", "720"])
def test_real_media_presets(http_source, engine, quality):
    if not http_source["video"].exists():
        pytest.skip("FFmpeg is needed for media fixtures")
    manager, store, config = engine
    job = manager.submit(JobRequest(url=http_source["url"] + "/watch", mode="media", quality=quality))
    done = wait_for(store, job["id"], {"completed", "failed"}, timeout=30)
    assert done["status"] == "completed", done["error"]
    suffix = ".mp3" if quality == "audio" else ".mp4"
    files = list(settled_job_folder(manager, job["id"]).glob("*" + suffix))
    assert files and files[0].stat().st_size > 100


def test_real_media_playlist(http_source, engine):
    if not http_source["video"].exists():
        pytest.skip("FFmpeg is needed for media fixtures")
    manager, store, config = engine
    job = manager.submit(JobRequest(url=http_source["url"] + "/playlist", mode="media", playlist=True))
    done = wait_for(store, job["id"], {"completed", "failed"}, timeout=30)
    assert done["status"] == "completed", done["error"]
    files = list(settled_job_folder(manager, job["id"]).glob("*.mp4"))
    assert len(files) == 2


def test_media_cancel_stops_subprocess(http_source, engine):
    manager, store, config = engine
    job = manager.submit(JobRequest(url=http_source["url"] + "/watch", mode="media", rate_limit=100))
    wait_for(store, job["id"], {"downloading"}, timeout=20)
    manager.action(job["id"], "cancel")
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        with manager.lock:
            if job["id"] not in manager.active:
                break
        time.sleep(0.05)
    with manager.lock:
        assert job["id"] not in manager.active
    assert store.get(job["id"])["status"] == "cancelled"
    assert not any(t.name == "dotrys-media-reader" for t in threading.enumerate())


def test_media_cookie_input_is_read_only(http_source, tmp_path):
    cookie = tmp_path / "cookies.txt"
    content = "# Netscape HTTP Cookie File\n127.0.0.1\tFALSE\t/\tFALSE\t0\tdotrys_test\tallowed\n"
    cookie.write_text(content)
    config = Config(tmp_path, tmp_path / "downloads", allow_private_network=True, cookie_file=cookie)
    probe(http_source["url"] + "/watch", config, mode="media")
    assert cookie.read_text() == content, "Inspection must not rewrite the operator's cookie file"
    assert any("dotrys_test=allowed" in headers.get("Cookie", "")
               for _, headers in http_source["requests"])


def test_ui_saved_cookie_file_is_used_without_restart(http_source, tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "cookies.txt").write_text(
        "# Netscape HTTP Cookie File\n127.0.0.1\tFALSE\t/\tFALSE\t0\tdotrys_saved\tyes\n"
    )
    config = Config(data, tmp_path / "downloads", allow_private_network=True)
    probe(http_source["url"] + "/watch", config, mode="media")
    assert any("dotrys_saved=yes" in headers.get("Cookie", "")
               for _, headers in http_source["requests"])


def test_media_options_do_not_hand_ytdlp_a_writable_cookie_path(tmp_path):
    cookie = tmp_path / "cookies.txt"
    cookie.write_text("# Netscape HTTP Cookie File\n.example.com\tTRUE\t/\tFALSE\t0\tname\tvalue\n")
    config = Config(tmp_path / "data", tmp_path / "downloads", cookie_file=cookie)
    job = JobRequest(url="https://www.youtube.com/watch?v=abcdefghijk", mode="media").model_dump()
    options = media_options(job, tmp_path, config)
    assert "cookiefile" not in options


def test_missing_cookie_file_does_not_crash_probe(http_source, tmp_path):
    config = Config(
        tmp_path / "data", tmp_path / "downloads", allow_private_network=True,
        cookie_file=tmp_path / "missing-cookies.txt",
    )
    info = probe(http_source["url"] + "/watch", config, mode="media")
    assert info["engine"] == "media"
    assert "fixture" in info["title"].lower()


def test_media_retry_options_use_bounded_youtube_fallback_clients(tmp_path):
    config = Config(tmp_path / "data", tmp_path / "downloads")
    job = JobRequest(url="https://www.youtube.com/watch?v=abcdefghijk", mode="media").model_dump()
    initial = media_options(job, tmp_path, config)
    assert initial["extractor_retries"] == 3
    assert "extractor_args" not in initial
    first = media_options(job, tmp_path, config, attempt=1)
    second = media_options(job, tmp_path, config, attempt=2)
    clamped = media_options(job, tmp_path, config, attempt=99)
    for options in (first, second):
        clients = options["extractor_args"]["youtube"]["player_client"]
        assert clients and len(clients) <= 5
        assert len(set(clients)) == len(clients)
        assert all(client and not client.startswith("-") for client in clients)
    assert first["extractor_args"] != second["extractor_args"]
    assert clamped["extractor_args"] == second["extractor_args"]
    generic = media_options({**job, "url": "https://example.com/watch"}, tmp_path, config, attempt=1)
    assert "extractor_args" not in generic


def test_rotated_cookie_warning_adds_worker_guidance():
    from dotrys.media_worker import QuietLogger, error_message

    logger = QuietLogger()
    logger.warning(
        "The provided YouTube account cookies are no longer valid. "
        "They have likely been rotated in the browser as a security measure."
    )
    message = error_message(
        ValueError("ERROR: [youtube] abcdefghijk: Sign in to confirm you're not a bot. "
                   "Use --cookies-from-browser or --cookies for the authentication."),
        logger,
    )
    assert "fresh cookies.txt export" in message


def test_retryable_failure_classification():
    import httpx
    from dotrys.manager import is_retryable_failure

    request = httpx.Request("GET", "https://example.com/file")
    assert is_retryable_failure(ValueError(
        "ERROR: [youtube] abcdefghijk: Sign in to confirm you’re not a bot. "
        "Use --cookies-from-browser or --cookies for the authentication."
    ))
    assert is_retryable_failure(httpx.ConnectError("connection reset"))
    assert is_retryable_failure(httpx.HTTPStatusError(
        "503", request=request, response=httpx.Response(503, request=request),
    ))
    assert not is_retryable_failure(httpx.HTTPStatusError(
        "404", request=request, response=httpx.Response(404, request=request),
    ))
    assert not is_retryable_failure(ValueError("ERROR: Unsupported URL: https://example.com/foo"))
    assert not is_retryable_failure(ValueError("ERROR: [youtube] abcdefghijk: Video unavailable"))
    assert not is_retryable_failure(ValueError("ERROR: Requested format is not available"))
    assert not is_retryable_failure(OSError("No space left on device"))


def test_playlist_requires_opt_in(http_source, engine):
    if not http_source["video"].exists():
        pytest.skip("FFmpeg is needed for media fixtures")
    manager, store, config = engine
    job = manager.submit(JobRequest(url=http_source["url"] + "/playlist", mode="media"))
    done = wait_for(store, job["id"], {"completed", "failed"}, timeout=30)
    assert done["status"] == "completed", done["error"]
    assert len(list(settled_job_folder(manager, job["id"]).glob("*.mp4"))) == 1


def test_archived_playlist_retry_completes(http_source, tmp_path):
    if not http_source["video"].exists():
        pytest.skip("FFmpeg is needed for media fixtures")
    config = Config(tmp_path, tmp_path / "downloads", allow_private_network=True)
    folder = tmp_path / "job"
    payload = worker_payload("download", {"url": http_source["url"] + "/playlist",
                                          "quality": "best", "playlist": True}, folder, config)
    run_worker(payload, threading.Event(), lambda event: None)
    assert (folder / ".archive.txt").stat().st_size
    # A retry after every entry finished must succeed without redownloading.
    result = run_worker(payload, threading.Event(), lambda event: None)
    assert result["title"]


def _process_exists(pid):
    if os.path.isdir(f"/proc/{pid}"):
        try:
            return open(f"/proc/{pid}/stat").read().split()[2] != "Z"
        except (OSError, IndexError):
            return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def _wait_gone(pid, timeout=6):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not _process_exists(pid):
            return True
        time.sleep(0.05)
    return False


def test_restart_kills_orphaned_worker(tmp_path):
    config = Config(tmp_path, tmp_path / "downloads")
    store = Store(tmp_path / "queue.db")
    job = store.create(JobRequest(url="https://example.com/file"))
    orphan = subprocess.Popen([sys.executable, "-c",
                               "import time, dotrys.media_worker; time.sleep(60)"],
                              start_new_session=True)
    try:
        store.update(job["id"], status="paused", worker_pid=orphan.pid)
        manager = Manager(store, config)
        manager.start()
        assert orphan.wait(timeout=6) is not None, "Recovered service must kill its orphaned worker"
        assert store.get(job["id"])["worker_pid"] is None
        manager.close()
    finally:
        if orphan.poll() is None:
            orphan.kill()
            orphan.wait()
        store.close()


def test_worker_dies_with_parent(tmp_path):
    marker = tmp_path / "ready"
    child_code = (
        "import sys, time, dotrys.media_worker as m; "
        "g = getattr(m, '_parent_death_guard', None); g and g(); "
        f"open({str(marker)!r}, 'w').write('ready'); time.sleep(60)"
    )
    wrapper = (
        "import subprocess, sys, time; "
        f"child = subprocess.Popen([sys.executable, '-c', {child_code!r}]); "
        "print(child.pid, flush=True); time.sleep(60)"
    )
    parent = subprocess.Popen([sys.executable, "-c", wrapper], stdout=subprocess.PIPE,
                              text=True, start_new_session=True)
    child_pid = int(parent.stdout.readline())
    try:
        deadline = time.monotonic() + 10
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert marker.exists(), "child worker did not start"
        parent.kill()
        parent.wait(timeout=5)
        assert _wait_gone(child_pid), "media worker survived the death of its parent"
    finally:
        if parent.poll() is None:
            parent.kill()
            parent.wait()
        if _process_exists(child_pid):
            os.kill(child_pid, signal.SIGKILL)


def test_terminate_kills_sigterm_immune_descendant(tmp_path):
    pidfile = tmp_path / "child.pid"
    script = (
        "import os, signal, sys, time\n"
        "pid = os.fork()\n"
        "if pid == 0:\n"
        "    signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        f"    open({str(pidfile)!r}, 'w').write(str(os.getpid()))\n"
        "    time.sleep(60)\n"
        "    os._exit(0)\n"
        "os._exit(0)\n"
    )
    leader = subprocess.Popen([sys.executable, "-c", script], start_new_session=True)
    try:
        deadline = time.monotonic() + 10
        while not pidfile.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        child_pid = int(pidfile.read_text())
        leader.wait(timeout=5)
        _terminate(leader)
        assert _wait_gone(child_pid), "SIGTERM-immune descendant escaped cancellation"
    finally:
        if leader.poll() is None:
            leader.kill()
            leader.wait()
        if pidfile.exists() and _process_exists(int(pidfile.read_text())):
            os.kill(int(pidfile.read_text()), signal.SIGKILL)


@pytest.mark.parametrize("name", ["legitimate.part", "legitimate.ytdl", "legitimate.tmp"])
def test_completed_reserved_suffix_files_are_visible(http_source, engine, name):
    manager, store, config = engine
    job = manager.submit(JobRequest(url=http_source["url"] + "/file", filename=name))
    done = wait_for(store, job["id"], {"completed", "failed"})
    assert done["status"] == "completed", done["error"]
    assert [file["name"] for file in manager.files(job["id"])] == [name]


def test_completed_folder_matches_download_title(http_source, engine):
    manager, store, _config = engine
    job = manager.submit(JobRequest(url=http_source["url"] + "/file"))
    done = wait_for(store, job["id"], {"completed", "failed"})
    assert done["status"] == "completed", done["error"]
    folder = settled_job_folder(manager, job["id"])
    assert folder.name != job["id"]
    assert folder.name.startswith("sample.bin [")
    assert folder.name.endswith("]")
    assert (folder / "sample.bin").read_bytes() == http_source["payload"]


def test_shared_drama_folder_and_episode_labels(http_source, engine):
    if not http_source["video"].exists():
        pytest.skip("FFmpeg is needed for media fixtures")
    manager, store, _config = engine
    common = {
        "mode": "media",
        "collection_id": "7720847348070519826",
        "collection_title": "A Shared Drama",
    }
    first = manager.submit(JobRequest(url=http_source["url"] + "/video.mp4", episode=1, **common))
    second = manager.submit(JobRequest(url=http_source["url"] + "/video2.mp4", episode=2, **common))
    for job in (first, second):
        done = wait_for(store, job["id"], {"completed", "failed"}, timeout=30)
        assert done["status"] == "completed", done["error"]
    folder = manager.job_folder(first["id"])
    assert folder == manager.job_folder(second["id"])
    assert folder.name.startswith("A Shared Drama [")
    first_files = [file["name"] for file in manager.files(first["id"])]
    second_files = [file["name"] for file in manager.files(second["id"])]
    assert first_files and all(name.startswith("Episode 001") for name in first_files)
    assert second_files and all(name.startswith("Episode 002") for name in second_files)
    assert len(list(folder.glob("Episode 001*"))) == len(first_files)
    assert len(list(folder.glob("Episode 002*"))) == len(second_files)


def test_shared_playlist_folder_and_track_labels(http_source, engine):
    if not http_source["video"].exists():
        pytest.skip("FFmpeg is needed for media fixtures")
    manager, store, _config = engine
    common = {
        "mode": "media",
        "collection_id": "OLAK5uy_m6AcBqsu2DD0wP5mzdgt2uDoYMzqlCmPk",
        "collection_kind": "youtube-playlist",
        "collection_title": "A Shared Album",
    }
    first = manager.submit(JobRequest(url=http_source["url"] + "/video.mp4", episode=1, **common))
    second = manager.submit(JobRequest(url=http_source["url"] + "/video2.mp4", episode=2, **common))
    for job in (first, second):
        done = wait_for(store, job["id"], {"completed", "failed"}, timeout=30)
        assert done["status"] == "completed", done["error"]
    folder = manager.job_folder(first["id"])
    assert folder == manager.job_folder(second["id"])
    assert folder.name.startswith("A Shared Album [")
    first_files = [file["name"] for file in manager.files(first["id"])]
    second_files = [file["name"] for file in manager.files(second["id"])]
    assert first_files and all(name.startswith("Track 001") for name in first_files)
    assert second_files and all(name.startswith("Track 002") for name in second_files)
    assert len(list(folder.glob("Track 001*"))) == len(first_files)
    assert len(list(folder.glob("Track 002*"))) == len(second_files)


def test_bulk_actions_pause_resume_stop_delete(http_source, engine):
    manager, store, _config = engine
    future = datetime.now(UTC) + timedelta(hours=1)
    jobs = [manager.submit(JobRequest(url=http_source["url"] + "/file", scheduled_at=future)) for _ in range(2)]
    assert manager.bulk_action("pause") == {"action": "pause", "changed": 2, "skipped": 0}
    assert all(store.get(job["id"])["status"] == "paused" for job in jobs)
    assert manager.bulk_action("resume")["changed"] == 2
    assert all(store.get(job["id"])["status"] == "queued" for job in jobs)
    # An active/queued record is never deleted out from under a worker.
    assert manager.bulk_action("delete") == {"action": "delete", "changed": 0, "skipped": 2}
    assert manager.bulk_action("cancel")["changed"] == 2
    assert manager.bulk_action("delete") == {"action": "delete", "changed": 2, "skipped": 0}
    assert store.list() == []


def test_raw_shortdrama_submission_is_rejected_with_guidance(tmp_path):
    store = Store(tmp_path / "queue.db")
    manager = Manager(store, Config(tmp_path, tmp_path / "downloads"))
    with pytest.raises(ValueError, match="episode picker"):
        manager.submit(JobRequest(url="https://www.tiktok.com/shortdrama/episode/7720847348070519826/1"))
    store.close()


def test_raw_youtube_playlist_submission_is_rejected_with_guidance(tmp_path):
    store = Store(tmp_path / "queue.db")
    manager = Manager(store, Config(tmp_path, tmp_path / "downloads"))
    with pytest.raises(ValueError, match="track list"):
        manager.submit(JobRequest(
            url="https://music.youtube.com/playlist?list=OLAK5uy_m6AcBqsu2DD0wP5mzdgt2uDoYMzqlCmPk",
            playlist=True,
        ))
    store.close()


def test_restart_promotes_legacy_uuid_folder(tmp_path):
    config = Config(tmp_path, tmp_path / "downloads")
    config.prepare()
    store = Store(tmp_path / "queue.db")
    job = store.create(JobRequest(url="https://example.com/legacy.bin"))
    legacy = config.download_dir / job["id"]
    legacy.mkdir()
    (legacy / "legacy.bin").write_bytes(b"legacy")
    store.update(job["id"], status="completed", title="A friendly title", folder=None)
    manager = Manager(store, config)
    manager.start()
    try:
        deadline = time.monotonic() + 5
        while manager.job_folder(job["id"]).name == job["id"] and time.monotonic() < deadline:
            time.sleep(0.03)
        folder = manager.job_folder(job["id"])
        assert folder.name == f"A friendly title [{job['id'][:8]}]"
        assert (folder / "legacy.bin").read_bytes() == b"legacy"
        assert not legacy.exists()
    finally:
        manager.close()
        store.close()
