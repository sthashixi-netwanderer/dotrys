"""Local-only API, Electron desktop shell endpoints, and bundled dashboard."""

import mimetypes
import os
import platform
import shutil
import subprocess
import sys
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from yt_dlp.version import __version__ as yt_dlp_version

from . import thumbnails
from . import __version__
from .config import Config
from .cookie_store import remove as remove_cookies
from .cookie_store import save as save_cookies
from .cookie_store import status as cookie_status
from .discover import resolve_thumbnail, tiktok_dramas, youtube_search
from .manager import Manager
from .media import extractors, probe
from .models import CookieInput, JobRequest, ProbeRequest, Settings
from .ownership import DataDirectoryLock
from .security import contained_file, validate_public_url
from .store import Store
from .updates import UpdateChecker

WEBUI = Path(__file__).parent / "webui"
MISSING_UI = """<!doctype html><html><head><title>Dotrys</title></head><body>
<h1>Dotrys</h1><p>The web interface has not been built. Run <code>npm install &amp;&amp; npm run build</code>,
then restart Dotrys.</p></body></html>"""


def media_type(name: str) -> str | None:
    guessed, _encoding = mimetypes.guess_type(name)
    if guessed and (guessed.startswith("audio/") or guessed.startswith("video/")):
        return guessed
    return None


def open_default_app(path: Path) -> None:
    """Open a verified local media file with the desktop's default application."""
    if os.name == "nt":
        os.startfile(path)  # type: ignore[attr-defined]
        return
    command = ["open", str(path)] if sys.platform == "darwin" else ["xdg-open", str(path)]
    subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


def reveal_in_folder(path: Path) -> None:
    """Open the desktop file manager on the file's folder with the file selected."""
    resolved = path.resolve()
    if os.name == "nt":
        subprocess.Popen(["explorer", f"/select,{resolved}"], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
        return
    if sys.platform == "darwin":
        subprocess.Popen(["open", "-R", str(resolved)], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
        return
    # The freedesktop file-manager interface highlights the file in Nautilus,
    # Dolphin, Nemo, Thunar and others. Fall back to opening the folder when no
    # file manager implements it.
    if shutil.which("dbus-send"):
        try:
            shown = subprocess.run(
                ["dbus-send", "--session", "--dest=org.freedesktop.FileManager1",
                 "--type=method_call", "/org/freedesktop/FileManager1",
                 "org.freedesktop.FileManager1.ShowItems",
                 f"array:string:{resolved.as_uri()}", "string:"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5, check=False,
            )
            if shown.returncode == 0:
                return
        except (OSError, subprocess.TimeoutExpired):
            pass
    subprocess.Popen(["xdg-open", str(resolved.parent)], stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


def create_app(config: Config | None = None) -> FastAPI:
    config = config or Config.from_env()
    inspections = threading.BoundedSemaphore(2)
    discoveries = threading.BoundedSemaphore(2)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        config.prepare()
        with DataDirectoryLock(config.data_dir):
            store = Store(config.data_dir / "queue.db")
            manager = Manager(store, config)
            updater = UpdateChecker(config)
            app.state.store, app.state.manager, app.state.updater = store, manager, updater
            manager.start()
            updater.start()
            try:
                yield
            finally:
                updater.stop()
                manager.close()
                store.close()

    app = FastAPI(title="Dotrys", version=__version__, lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        host = request.headers.get("host", "")
        try:
            parsed = urlsplit("http://" + host)
            valid_host = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
            valid_host = valid_host and not parsed.username and not parsed.path
            valid_host = valid_host and parsed.port != 0
        except ValueError:
            valid_host = False
        origin = request.headers.get("origin")
        expected_origin = f"{request.url.scheme}://{host}"
        dev_origin = config.dev_origin
        allowed_origin = origin == expected_origin or (dev_origin is not None and origin == dev_origin)
        cross_site = request.headers.get("sec-fetch-site") == "cross-site" and origin != dev_origin
        denied = not valid_host or (origin is not None and not allowed_origin) or cross_site
        cors_headers = {}
        if origin is not None and dev_origin is not None and origin == dev_origin:
            cors_headers = {
                "Access-Control-Allow-Origin": dev_origin,
                "Access-Control-Allow-Headers": "Content-Type, X-Dotrys-Client",
                "Access-Control-Allow-Methods": "GET, HEAD, POST, PUT, DELETE, OPTIONS",
                "Access-Control-Max-Age": "600",
                "Vary": "Origin",
            }
        if request.method == "OPTIONS" and origin == dev_origin and dev_origin is not None:
            denied = not valid_host
            if not denied:
                response = Response(status_code=204, headers=cors_headers)
                response.headers.update({"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})
                return response
        if request.url.path.startswith("/api/") and request.method not in {"GET", "HEAD", "OPTIONS"}:
            denied = denied or request.headers.get("x-dotrys-client") != "dotrys"
        if denied:
            response = JSONResponse({"detail": "Dotrys accepts same-origin local clients only"}, status_code=403)
        else:
            response = await call_next(request)
        response.headers.update(cors_headers)
        response.headers.update({
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "no-referrer",
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; font-src 'self'; media-src 'self' blob:; connect-src 'self'; "
            "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
        })
        return response

    @app.exception_handler(KeyError)
    async def missing(request: Request, exc: KeyError):
        return JSONResponse({"detail": "Download not found"}, status_code=404)

    @app.get("/")
    def index():
        path = WEBUI / "index.html"
        if not path.is_file():
            return HTMLResponse(MISSING_UI, status_code=503)
        return FileResponse(path)

    @app.get("/api/health")
    def health():
        return {"status": "ok", "name": "Dotrys", "version": __version__}

    @app.get("/api/jobs")
    def jobs(request: Request):
        return request.app.state.store.list()

    @app.post("/api/jobs", status_code=201)
    def add_job(body: JobRequest, request: Request):
        try:
            return request.app.state.manager.submit(body)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.get("/api/jobs/{job_id}")
    def get_job(job_id: str, request: Request):
        return request.app.state.store.get(job_id)

    @app.get("/api/jobs/{job_id}/files")
    def files(job_id: str, request: Request):
        result = []
        for file in request.app.state.manager.files(job_id):
            encoded = quote(file["name"], safe="")
            kind = media_type(file["name"])
            result.append({
                **file,
                "url": f"/api/files/{job_id}/{encoded}",
                "media_type": kind,
                "preview_url": f"/api/files/{job_id}/{encoded}/preview" if kind else None,
            })
        return result

    @app.get("/api/jobs/{job_id}/thumbnail")
    def thumbnail(job_id: str, request: Request):
        job = request.app.state.store.get(job_id)
        existing = thumbnails.cached(config.data_dir, job_id)
        if existing:
            path, media_type = existing
            return FileResponse(path, media_type=media_type)
        url = job.get("thumbnail_url")
        if not url:
            raise HTTPException(404, "No thumbnail is available")
        try:
            data, content_type = thumbnails.fetch(
                url,
                lambda target: validate_public_url(target, config.allow_private_network),
                config.proxy,
            )
            path, media_type = thumbnails.save(config.data_dir, job_id, data, content_type)
        except (ValueError, httpx.HTTPError, OSError) as exc:
            raise HTTPException(404, "Thumbnail is unavailable") from exc
        return FileResponse(path, media_type=media_type)

    @app.get("/api/files/{job_id}/{name}")
    def attachment(job_id: str, name: str, request: Request):
        job = request.app.state.store.get(job_id)
        if job["status"] != "completed":
            raise HTTPException(409, "Files are available after the download completes")
        if name not in {file["name"] for file in request.app.state.manager.files(job_id)}:
            raise HTTPException(404, "File not found")
        try:
            path = contained_file(request.app.state.manager.job_folder(job_id), name)
        except ValueError as exc:
            raise HTTPException(404, "File not found") from exc
        return FileResponse(path, filename=name, media_type="application/octet-stream",
                            content_disposition_type="attachment")

    def verified_media(job_id: str, name: str, request: Request) -> tuple[Path, str]:
        job = request.app.state.store.get(job_id)
        if job["status"] != "completed":
            raise HTTPException(409, "Media is available after the download completes")
        if name not in {file["name"] for file in request.app.state.manager.files(job_id)}:
            raise HTTPException(404, "File not found")
        kind = media_type(name)
        if not kind:
            raise HTTPException(404, "Only audio and video files can be played or opened")
        try:
            path = contained_file(request.app.state.manager.job_folder(job_id), name)
        except ValueError as exc:
            raise HTTPException(404, "File not found") from exc
        return path, kind

    @app.get("/api/files/{job_id}/{name}/preview")
    def preview(job_id: str, name: str, request: Request):
        path, kind = verified_media(job_id, name, request)
        return FileResponse(path, filename=name, media_type=kind,
                            content_disposition_type="inline")

    @app.post("/api/files/{job_id}/{name}/open")
    def open_file(job_id: str, name: str, request: Request):
        path, _kind = verified_media(job_id, name, request)
        try:
            open_default_app(path)
        except OSError as exc:
            raise HTTPException(400, f"Could not open the default application: {exc}") from exc
        return {"opened": True}

    @app.post("/api/jobs/{job_id}/reveal")
    def reveal(job_id: str, request: Request):
        job = request.app.state.store.get(job_id)
        if job["status"] != "completed":
            raise HTTPException(409, "Files are available after the download completes")
        manager = request.app.state.manager
        files = manager.files(job_id)
        if not files:
            raise HTTPException(404, "No downloaded files found")
        primary = max(files, key=lambda file: file["size"])
        try:
            path = contained_file(manager.job_folder(job_id), primary["name"])
        except ValueError as exc:
            raise HTTPException(404, "File not found") from exc
        try:
            reveal_in_folder(path)
        except OSError as exc:
            raise HTTPException(400, f"Could not open the download folder: {exc}") from exc
        return {"revealed": True, "name": primary["name"]}

    @app.post("/api/bulk/{action}")
    def bulk(action: str, request: Request):
        try:
            return request.app.state.manager.bulk_action(action)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post("/api/jobs/{job_id}/{action}")
    def action(job_id: str, action: str, request: Request):
        if action not in {"pause", "resume", "cancel", "retry"}:
            raise HTTPException(404, "Unknown download action")
        try:
            return request.app.state.manager.action(job_id, action)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.delete("/api/jobs/{job_id}")
    def remove_job(job_id: str, request: Request):
        try:
            return request.app.state.manager.action(job_id, "delete")
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get("/api/settings")
    def settings(request: Request):
        return request.app.state.store.settings()

    @app.put("/api/settings")
    def save_settings(body: Settings, request: Request):
        result = request.app.state.store.set_settings(body.model_dump())
        request.app.state.manager.wake.set()
        return result

    @app.get("/api/cookies")
    def cookies():
        return cookie_status(config)

    @app.put("/api/cookies")
    def cookies_save(body: CookieInput):
        try:
            return save_cookies(config, body.content, merge=body.merge)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.delete("/api/cookies")
    def cookies_remove():
        try:
            return remove_cookies(config)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post("/api/probe")
    def inspect(body: ProbeRequest):
        if not inspections.acquire(blocking=False):
            raise HTTPException(429, "Two inspections are already running. Try again shortly.")
        try:
            return probe(body.url, config, body.mode, body.playlist)
        except (ValueError, TimeoutError, httpx.HTTPError, OSError) as exc:
            raise HTTPException(400, str(exc)[:2000]) from exc
        finally:
            inspections.release()

    @app.get("/api/system")
    def system():
        disk = shutil.disk_usage(config.download_dir)
        return {"name": "Dotrys", "version": __version__, "yt_dlp_version": yt_dlp_version,
                "python": platform.python_version(), "platform": platform.system(),
                "ffmpeg": bool(shutil.which("ffmpeg")), "ffprobe": bool(shutil.which("ffprobe")),
                "js_runtime": next((name for name in ("deno", "node") if shutil.which(name)), None),
                "extractor_count": len(extractors()), "download_dir": str(config.download_dir.resolve()),
                "disk_free": disk.free, "disk_total": disk.total, "disk_used": disk.used,
                "cookies_configured": config.effective_cookie_file is not None,
                "proxy_configured": bool(config.proxy), "private_network_enabled": config.allow_private_network,
                "update_check_enabled": config.update_check,
                "update_interval": config.update_interval}

    @app.get("/api/updates")
    def updates(request: Request):
        return request.app.state.updater.snapshot()

    @app.post("/api/updates/check")
    def check_updates(request: Request):
        return request.app.state.updater.check(force=True)

    @app.post("/api/updates/apply")
    def apply_updates(request: Request):
        try:
            return request.app.state.updater.apply()
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        except Exception as exc:
            raise HTTPException(502, str(exc)[:1500]) from exc

    @app.get("/api/sites")
    def sites(q: str = Query(default="", max_length=100)):
        names = sorted({ie.IE_NAME for ie in extractors() if q.lower() in ie.IE_NAME.lower()})
        return {"total": len(names), "sites": names[:200]}

    @app.get("/api/discover/tiktok")
    def discover_tiktok(request: Request, q: str = Query(default="", max_length=200),
                        offset: int = Query(default=0, ge=0, le=10_000),
                        limit: int = Query(default=12, ge=1, le=50)):
        if not discoveries.acquire(blocking=False):
            raise HTTPException(429, "Two discovery requests are already running. Try again shortly.")
        try:
            return tiktok_dramas(q, config, offset, limit, request.app.state.store.archive_keys())
        except ValueError as exc:
            raise HTTPException(400, str(exc)[:1000]) from exc
        finally:
            discoveries.release()

    @app.get("/api/discover/youtube")
    def discover_youtube(request: Request, q: str = Query(min_length=1, max_length=200),
                         offset: int = Query(default=0, ge=0, le=500),
                         limit: int = Query(default=12, ge=1, le=50)):
        if not discoveries.acquire(blocking=False):
            raise HTTPException(429, "Two discovery requests are already running. Try again shortly.")
        try:
            return youtube_search(q, config, offset, limit,
                                   archived=request.app.state.store.archive_keys())
        except (ValueError, TimeoutError) as exc:
            raise HTTPException(400, str(exc)[:1000]) from exc
        finally:
            discoveries.release()

    @app.get("/api/discover/thumbnail/{token}")
    def discover_thumbnail(token: str):
        url = resolve_thumbnail(token)
        if not url:
            raise HTTPException(404, "Thumbnail not found")
        existing = thumbnails.cached(config.data_dir, f"discover-{token}")
        if existing:
            path, media_type = existing
            return FileResponse(path, media_type=media_type)
        try:
            data, content_type = thumbnails.fetch(
                url,
                lambda target: validate_public_url(target, config.allow_private_network),
                config.proxy,
            )
            path, media_type = thumbnails.save(config.data_dir, f"discover-{token}", data, content_type)
        except (ValueError, httpx.HTTPError, OSError) as exc:
            raise HTTPException(404, "Thumbnail is unavailable") from exc
        return FileResponse(path, media_type=media_type)

    @app.get("/{path:path}")
    def webui(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "API endpoint not found")
        candidate = (WEBUI / path).resolve() if path else WEBUI / "index.html"
        if path and candidate.is_relative_to(WEBUI.resolve()) and candidate.is_file() and not candidate.is_symlink():
            return FileResponse(candidate)
        index = WEBUI / "index.html"
        if not index.is_file():
            return HTMLResponse(MISSING_UI, status_code=503)
        return FileResponse(index)

    return app
