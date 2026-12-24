import re
import subprocess
import time
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from dotrys.app import create_app
from dotrys.config import Config
from dotrys.models import JobRequest

HEADERS = {"X-Dotrys-Client": "dotrys"}
COOKIE_TEXT = (
    "# Netscape HTTP Cookie File\n"
    ".tiktok.com\tTRUE\t/\tTRUE\t0\tsessionid\tsecret-value\n"
)
YOUTUBE_COOKIE_TEXT = (
    "# Netscape HTTP Cookie File\n"
    ".youtube.com\tTRUE\t/\tTRUE\t0\tSID\tfake-youtube-value\n"
)


@pytest.fixture
def client(tmp_path):
    config = Config(tmp_path / "data", tmp_path / "downloads", allow_private_network=True)
    with TestClient(create_app(config), base_url="http://127.0.0.1:8765") as instance:
        yield instance


def scheduled(url="https://example.com/file"):
    return {"url": url, "scheduled_at": (datetime.now(UTC) + timedelta(days=1)).isoformat()}


def test_assets_and_system_diagnostics(client):
    response = client.get("/")
    assert response.status_code == 200
    assert 'id="root"' in response.text
    assert "Dotrys" in response.text
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    asset = re.search(r'src="(/assets/[^"]+\.js)"', response.text)
    assert asset, response.text
    assert client.get(asset.group(1)).status_code == 200
    assert client.get("/brand/dotrys-mark.svg").status_code == 200
    assert "svg" in client.get("/brand/dotrys-mark.svg").headers["content-type"]
    assert client.get("/some/client/route").text == response.text
    assert client.get("/api/not-real").status_code == 404
    assert client.get("/api/health").json()["status"] == "ok"
    data = client.get("/api/system").json()
    assert data["name"] == "Dotrys"
    assert data["yt_dlp_version"]
    assert data["extractor_count"] > 1000
    assert isinstance(data["disk_free"], int)
    assert data["disk_total"] >= data["disk_free"] > 0


def test_local_service_security(client):
    assert client.post("/api/jobs", json=scheduled()).status_code == 403
    assert client.post("/api/jobs", json=scheduled(), headers={**HEADERS, "Origin": "https://evil.test"}).status_code == 403
    assert client.get("/api/jobs", headers={"Host": "evil.test"}).status_code == 403
    assert client.get("/api/jobs", headers={"Origin": "null"}).status_code == 403
    assert client.post("/api/jobs", json=scheduled(), headers={**HEADERS, "Origin": "http://127.0.0.1:8765"}).status_code == 201
    assert client.options("/api/jobs", headers={"Origin": "https://evil.test", "Access-Control-Request-Method": "POST"}).status_code == 403


def test_dev_origin_must_be_explicit(tmp_path):
    config = Config(tmp_path / "data", tmp_path / "downloads", dev_origin="http://localhost:5173")
    with TestClient(create_app(config), base_url="http://127.0.0.1:8765") as instance:
        preflight = instance.options(
            "/api/jobs",
            headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"},
        )
        assert preflight.status_code == 204
        assert preflight.headers["access-control-allow-origin"] == "http://localhost:5173"
        response = instance.post(
            "/api/jobs",
            json=scheduled(),
            headers={**HEADERS, "Origin": "http://localhost:5173"},
        )
        assert response.status_code == 201
        assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
        assert instance.get("/api/jobs", headers={"Origin": "http://localhost:9999"}).status_code == 403


def test_job_crud_and_errors(client):
    assert client.post("/api/jobs", json={"url": "file:///etc/passwd"}, headers=HEADERS).status_code == 422
    assert client.post("/api/jobs", json={**scheduled(), "exec": "whoami"}, headers=HEADERS).status_code == 422
    response = client.post("/api/jobs", json=scheduled(), headers=HEADERS)
    job = response.json()
    assert response.status_code == 201
    assert client.get("/api/jobs").json()[0]["id"] == job["id"]
    assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "queued"
    assert client.post(f"/api/jobs/{job['id']}/resume", headers=HEADERS).status_code == 409
    for action, expected in [("pause", "paused"), ("resume", "queued"), ("cancel", "cancelled")]:
        assert client.post(f"/api/jobs/{job['id']}/{action}", headers=HEADERS).json()["status"] == expected
    assert client.delete(f"/api/jobs/{job['id']}", headers=HEADERS).status_code == 200
    assert client.get(f"/api/jobs/{job['id']}").status_code == 404
    assert client.get("/api/jobs/missing").status_code == 404
    assert client.post("/api/jobs/missing/pause", headers=HEADERS).status_code == 404


def test_settings_and_sites(client):
    assert client.get("/api/settings").json()["max_concurrent"] == 3
    assert client.put("/api/settings", json={"max_concurrent": 2, "rate_limit": 1234}, headers=HEADERS).status_code == 200
    assert client.get("/api/settings").json()["rate_limit"] == 1234
    assert client.put("/api/settings", json={"max_concurrent": 99}, headers=HEADERS).status_code == 422
    sites = client.get("/api/sites?q=tiktok").json()
    assert any("tiktok" in site.lower() for site in sites["sites"])


def test_probe_real_transfer_and_download_attachment(client, http_source):
    url = http_source["url"] + "/file"
    response = client.post("/api/probe", json={"url": url}, headers=HEADERS)
    assert response.status_code == 200
    assert response.json()["size"] == len(http_source["payload"])
    assert response.json()["engine"] == "file"
    job = client.post("/api/jobs", json={"url": url}, headers=HEADERS).json()
    for _ in range(200):
        detail = client.get(f"/api/jobs/{job['id']}").json()
        if detail["status"] in {"completed", "failed"}:
            break
        time.sleep(0.03)
    assert detail["status"] == "completed", detail
    files = client.get(f"/api/jobs/{job['id']}/files").json()
    assert len(files) == 1
    response = client.get(files[0]["url"])
    assert response.content == http_source["payload"]
    assert "attachment" in response.headers["content-disposition"]
    assert response.headers["content-type"] == "application/octet-stream"
    assert client.get(f"/api/files/{job['id']}/.transfer.json").status_code == 404
    assert client.get(f"/api/files/{job['id']}/does-not-exist").status_code == 404
    assert client.get("/api/files/../queue.db").status_code == 404


def test_probe_error_not_internal_server_error(client, http_source):
    response = client.post("/api/probe", json={"url": http_source["url"] + "/missing"}, headers=HEADERS)
    assert response.status_code == 400
    assert "404" in response.json()["detail"]


def test_thumbnail_is_fetched_cached_and_validated(client, http_source):
    store = client.app.state.store
    job = store.create(JobRequest(url=http_source["url"] + "/file"))
    endpoint = f"/api/jobs/{job['id']}/thumbnail"
    assert client.get(endpoint).status_code == 404
    store.update(job["id"], thumbnail_url=http_source["url"] + "/thumb.png")
    response = client.get(endpoint)
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content == http_source["image"]
    # Cached artwork survives a later invalid/expired remote URL.
    store.update(job["id"], thumbnail_url="https://invalid.example/art.jpg")
    assert client.get(endpoint).content == http_source["image"]
    other = store.create(JobRequest(url=http_source["url"] + "/file"))
    store.update(other["id"], thumbnail_url=http_source["url"] + "/file")
    assert client.get(f"/api/jobs/{other['id']}/thumbnail").status_code == 404


def test_cookie_management_never_echoes_the_secret(client, tmp_path):
    assert client.get("/api/cookies").json()["configured"] is False
    assert client.put("/api/cookies", json={"content": COOKIE_TEXT}).status_code == 403
    assert client.put("/api/cookies", json={"content": "not a cookie"}, headers=HEADERS).status_code == 400
    saved = client.put("/api/cookies", json={"content": COOKIE_TEXT}, headers=HEADERS)
    assert saved.status_code == 200
    assert saved.json()["source"] == "saved"
    assert saved.json()["domains"] == ["tiktok.com"]
    merged = client.put("/api/cookies", json={"content": YOUTUBE_COOKIE_TEXT}, headers=HEADERS).json()
    assert merged["domains"] == ["tiktok.com", "youtube.com"]
    replaced = client.put(
        "/api/cookies", json={"content": COOKIE_TEXT, "merge": False}, headers=HEADERS
    ).json()
    assert replaced["domains"] == ["tiktok.com"]
    path = tmp_path / "data" / "cookies.txt"
    assert path.stat().st_mode & 0o777 == 0o600
    assert "secret-value" not in client.get("/api/cookies").text
    assert client.get("/api/system").json()["cookies_configured"] is True
    assert client.delete("/api/cookies", headers=HEADERS).json()["configured"] is False
    assert not path.exists()


def test_environment_cookies_are_read_only(tmp_path):
    cookie = tmp_path / "env-cookies.txt"
    cookie.write_text(COOKIE_TEXT)
    config = Config(tmp_path / "data", tmp_path / "downloads", cookie_file=cookie)
    with TestClient(create_app(config), base_url="http://127.0.0.1:8765") as instance:
        assert instance.get("/api/cookies").json()["source"] == "environment"
        assert instance.put("/api/cookies", json={"content": COOKIE_TEXT}, headers=HEADERS).status_code == 400
        assert instance.delete("/api/cookies", headers=HEADERS).status_code == 409


def test_bulk_api(client):
    for _ in range(2):
        assert client.post("/api/jobs", json=scheduled(), headers=HEADERS).status_code == 201
    assert client.post("/api/bulk/pause").status_code == 403
    assert client.post("/api/bulk/nope", headers=HEADERS).status_code == 409
    paused = client.post("/api/bulk/pause", headers=HEADERS).json()
    assert paused == {"action": "pause", "changed": 2, "skipped": 0}
    assert {job["status"] for job in client.get("/api/jobs").json()} == {"paused"}
    assert client.post("/api/bulk/resume", headers=HEADERS).json()["changed"] == 2
    assert client.post("/api/bulk/cancel", headers=HEADERS).json()["changed"] == 2
    assert client.post("/api/bulk/delete", headers=HEADERS).json()["changed"] == 2
    assert client.get("/api/jobs").json() == []


def test_discovery_api(client, monkeypatch):
    monkeypatch.setattr(
        "dotrys.app.tiktok_dramas",
        lambda q, config, offset, limit, archived=None: {"dramas": [{"id": q}], "note": None, "offset": offset, "has_more": False},
    )
    monkeypatch.setattr(
        "dotrys.app.youtube_search",
        lambda q, config, offset, limit, archived=None: {"videos": [{"title": q}], "note": None, "offset": offset, "has_more": False},
    )
    assert client.get("/api/discover/tiktok?q=7720847348070519826").json()["dramas"]
    assert client.get("/api/discover/tiktok").json()["dramas"]
    assert client.get("/api/discover/youtube?q=lofi&offset=12&limit=6").json()["offset"] == 12
    assert client.get("/api/discover/youtube?q=").status_code == 422


def test_discovery_thumbnail_proxy(client, http_source):
    from dotrys import discover

    local = discover.register_thumbnail(http_source["url"] + "/thumb.png")
    token = local.rsplit("/", 1)[-1]
    response = client.get(f"/api/discover/thumbnail/{token}")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content == http_source["image"]
    assert client.get("/api/discover/thumbnail/" + "0" * 24).status_code == 404


def test_media_preview_and_open_in_default_app(client, monkeypatch):
    store = client.app.state.store
    manager = client.app.state.manager
    job = store.create(JobRequest(url="https://example.com/song.mp3",
                                  scheduled_at=datetime.now(UTC) + timedelta(days=1)))
    folder = manager.job_folder(job["id"])
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "song.mp3").write_bytes(b"ID3" + b"\x00" * 100)
    (folder / "notes.txt").write_text("not media")
    store.update(job["id"], status="completed", title="Song")
    files = client.get(f"/api/jobs/{job['id']}/files").json()
    song = next(file for file in files if file["name"] == "song.mp3")
    assert song["media_type"] == "audio/mpeg"
    assert song["preview_url"].endswith("/song.mp3/preview")

    preview = client.get(song["preview_url"])
    assert preview.status_code == 200
    assert preview.headers["content-type"].startswith("audio/mpeg")
    assert preview.headers["content-disposition"].startswith("inline")
    ranged = client.get(song["preview_url"], headers={"Range": "bytes=0-3"})
    assert ranged.status_code == 206
    assert ranged.headers["content-range"].startswith("bytes 0-3/")
    assert ranged.content == b"ID3\x00"

    open_url = f"/api/files/{job['id']}/song.mp3/open"
    assert client.post(open_url).status_code == 403
    opened = []
    monkeypatch.setattr("dotrys.app.open_default_app", lambda path: opened.append(path))
    assert client.post(open_url, headers=HEADERS).status_code == 200
    assert opened[0].name == "song.mp3"
    assert client.get(f"/api/files/{job['id']}/notes.txt/preview").status_code == 404
    assert client.post(f"/api/files/{job['id']}/notes.txt/open", headers=HEADERS).status_code == 404

    revealed = []
    monkeypatch.setattr("dotrys.app.reveal_in_folder", lambda path: revealed.append(path))
    reveal_url = f"/api/jobs/{job['id']}/reveal"
    assert client.post(reveal_url).status_code == 403
    response = client.post(reveal_url, headers=HEADERS)
    assert response.status_code == 200
    assert response.json() == {"revealed": True, "name": "song.mp3"}
    assert revealed[0].name == "song.mp3"
    pending = store.create(JobRequest(url="https://example.com/pending.mp3",
                                      scheduled_at=datetime.now(UTC) + timedelta(days=1)))
    assert client.post(f"/api/jobs/{pending['id']}/reveal", headers=HEADERS).status_code == 409
    (folder / "song.mp3").unlink()
    (folder / "notes.txt").unlink()
    assert client.post(reveal_url, headers=HEADERS).status_code == 404


def test_reveal_in_folder_highlights_file_or_opens_folder(tmp_path, monkeypatch):
    from dotrys import app as app_module

    target = tmp_path / "doc name.pdf"
    target.write_bytes(b"x")
    calls = []
    monkeypatch.setattr(app_module.os, "name", "posix")
    monkeypatch.setattr(app_module.sys, "platform", "linux")
    monkeypatch.setattr(
        app_module.shutil, "which", lambda name: "/usr/bin/dbus-send" if name == "dbus-send" else None
    )
    monkeypatch.setattr(
        app_module.subprocess,
        "run",
        lambda command, **kwargs: (calls.append(command), subprocess.CompletedProcess(command, 0))[1],
    )
    app_module.reveal_in_folder(target)
    assert calls[0][-3] == "org.freedesktop.FileManager1.ShowItems"
    assert calls[0][-2] == f"array:string:{target.resolve().as_uri()}"
    assert calls[0][-1] == "string:"

    popped = []
    monkeypatch.setattr(app_module.subprocess, "Popen", lambda command, **kwargs: popped.append(command))
    monkeypatch.setattr(app_module.shutil, "which", lambda name: None)
    app_module.reveal_in_folder(target)
    assert popped == [["xdg-open", str(tmp_path)]]


def test_updates_api(client):
    updater = client.app.state.updater
    initial = client.get("/api/updates").json()
    assert initial["updates"] == []
    assert initial["app"]["current"]
    assert client.post("/api/updates/check").status_code == 403
    updater.fetch = lambda package: "9999.1.1"
    updater.app_fetch = lambda: {
        "version": "9999.0.0",
        "name": "Dotrys v9999.0.0",
        "url": "https://github.com/sthashixi-netwanderer/dotrys/releases/tag/v9999.0.0",
        "published_at": None,
    }
    checked = client.post("/api/updates/check", headers=HEADERS).json()
    assert {item["package"] for item in checked["updates"]} == {"yt-dlp", "yt-dlp-ejs"}
    assert checked["app"]["available"] is True
    assert checked["app"]["latest"] == "9999.0.0"
    updater.runner = lambda command: subprocess.CompletedProcess(command, 0, "updated", "")
    applied = client.post("/api/updates/apply", headers=HEADERS).json()
    assert applied["restart_required"] is True
    assert "updated" in applied["last_result"]
