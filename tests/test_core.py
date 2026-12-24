from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from dotrys.models import JobRequest, Settings
from dotrys.security import safe_filename, validate_public_url
from dotrys.store import Store


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://example.com/a", "https://u:p@example.com", "https://example.com/\nx", "--exec=x", "https://"])
def test_rejects_invalid_urls(url):
    with pytest.raises(ValidationError):
        JobRequest(url=url)


def test_defaults_and_schedule():
    job = JobRequest(url=" https://example.com/file ")
    assert job.url == "https://example.com/file"
    assert job.mode == "auto" and job.quality == "best" and not job.playlist
    future = datetime.now(UTC) + timedelta(hours=1)
    assert JobRequest(url=job.url, scheduled_at=future).scheduled_at.tzinfo
    with pytest.raises(ValidationError):
        JobRequest(url=job.url, scheduled_at="2027-01-01T10:00:00")
    with pytest.raises(ValidationError):
        JobRequest(url=job.url, filename="../../evil")
    with pytest.raises(ValidationError):
        JobRequest(url=job.url, quality="arbitrary syntax")


def test_collection_ids_and_kinds():
    job = JobRequest(
        url="https://www.youtube.com/watch?v=abcdefghijk",
        collection_id="OLAK5uy_m6AcBqsu2DD0wP5mzdgt2uDoYMzqlCmPk",
        collection_kind="youtube-playlist",
        collection_title="Album",
        episode=1,
    )
    assert job.collection_kind == "youtube-playlist"
    assert JobRequest(url=job.url, collection_id="7720847348070519826").collection_id
    for invalid in ("../evil", "bad id", "a", "1" * 5, "1" * 26):
        with pytest.raises(ValidationError):
            JobRequest(url=job.url, collection_id=invalid)
    with pytest.raises(ValidationError):
        JobRequest(url=job.url, collection_kind="youtube-playlist")
    with pytest.raises(ValidationError):
        JobRequest(url=job.url, episode=1)
    with pytest.raises(ValidationError):
        JobRequest(url=job.url, collection_id="valid-id", collection_kind="unknown")


@pytest.mark.parametrize("url", ["http://127.0.0.1/x", "http://[::1]/", "http://169.254.169.254/", "http://10.0.0.1/"])
def test_private_network_blocked(url):
    with pytest.raises(ValueError, match="public"):
        validate_public_url(url)
    assert validate_public_url(url, allow_private=True) == url


def test_filename_sanitization():
    assert "/" not in safe_filename("../../hello.txt")
    assert "\\" not in safe_filename("..\\evil.exe")
    assert safe_filename("CON.txt").upper() != "CON.TXT"
    assert safe_filename("...") == "download"
    assert len(safe_filename("a" * 400 + ".zip").encode()) <= 200


def test_archive_survives_history_deletion(tmp_path):
    store = Store(tmp_path / "queue.db")
    job = store.create(JobRequest(url="https://www.youtube.com/watch?v=abcdefghijk"))
    assert "youtube:video:abcdefghijk" in store.archive_keys()
    store.update(job["id"], status="completed")
    store.delete(job["id"])
    assert "youtube:video:abcdefghijk" in store.archive_keys()
    store.close()
    store = Store(tmp_path / "queue.db")
    assert "youtube:video:abcdefghijk" in store.archive_keys()
    store.close()


def test_store_persistence_transitions_and_recovery(tmp_path):
    path = tmp_path / "queue.db"
    store = Store(path)
    job = store.create(JobRequest(url="https://example.com/file"))
    assert job["status"] == "queued"
    assert store.transition(job["id"], "pause")["status"] == "paused"
    assert store.transition(job["id"], "resume")["status"] == "queued"
    store.update(job["id"], status="downloading", downloaded=42)
    store.close()
    store = Store(path)
    assert store.get(job["id"])["status"] == "paused"
    assert store.get(job["id"])["downloaded"] == 42
    assert store.transition(job["id"], "cancel")["status"] == "cancelled"
    assert store.transition(job["id"], "retry")["status"] == "queued"
    store.update(job["id"], status="completed")
    with pytest.raises(ValueError):
        store.transition(job["id"], "resume")
    assert len(store.list()) == 1
    with pytest.raises(KeyError):
        store.get("nonexistent")
    store.close()


def test_retry_state_resets_and_resume_clears_retry_schedule(tmp_path):
    store = Store(tmp_path / "queue.db")
    job = store.create(JobRequest(url="https://example.com/file"))
    assert job["auto_retries"] == 0
    assert job["retry_at"] is None
    store.update(job["id"], status="queued", auto_retries=2, retry_at="2026-01-01T00:00:00+00:00")
    paused = store.transition(job["id"], "pause")
    assert paused["status"] == "paused"
    resumed = store.transition(job["id"], "resume")
    assert resumed["status"] == "queued"
    assert resumed["retry_at"] is None
    store.update(job["id"], status="failed", auto_retries=2, retry_at="2026-01-01T00:00:00+00:00")
    retried = store.transition(job["id"], "retry")
    assert retried["status"] == "queued"
    assert retried["auto_retries"] == 0
    assert retried["retry_at"] is None
    store.close()


def test_settings_persist_and_validate(tmp_path):
    store = Store(tmp_path / "queue.db")
    assert store.settings()["max_concurrent"] == 3
    store.set_settings(Settings(max_concurrent=2, rate_limit=1024).model_dump())
    store.close()
    store = Store(tmp_path / "queue.db")
    assert store.settings()["max_concurrent"] == 2
    assert store.settings()["rate_limit"] == 1024
    with pytest.raises(ValidationError):
        Settings(max_concurrent=99)
    store.close()
