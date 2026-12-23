"""Streaming HTTP transfers with conservative, validator-backed resume."""

import json
import re
import threading
import time
from collections.abc import Callable
from email.message import Message
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

import httpx

from .security import safe_filename


class DownloadStopped(Exception):
    """Cooperative pause/cancel, not a transfer failure."""


def _check_stop(stop: threading.Event) -> None:
    if stop.is_set():
        raise DownloadStopped()


def open_response(client: httpx.Client, method: str, url: str, headers: dict,
                  validate_url: Callable[[str], str]) -> httpx.Response:
    """Manually follow redirects, validating every destination before connecting."""
    for _ in range(9):
        validate_url(url)
        request = client.build_request(method, url, headers=headers)
        response = client.send(request, stream=True)
        if response.status_code not in {301, 302, 303, 307, 308}:
            return response
        location = response.headers.get("location")
        response.close()
        if not location:
            raise ValueError("Server returned a redirect without a destination")
        url = urljoin(url, location)
    raise ValueError("Too many redirects")


def _filename(response: httpx.Response, override: str | None) -> str:
    message = Message()
    message["content-disposition"] = response.headers.get("content-disposition", "")
    name = override or message.get_filename() or unquote(urlsplit(str(response.url)).path.rsplit("/", 1)[-1])
    name = safe_filename(name or "download")
    # A leading dot would hide the file (and could collide with our internal
    # .transfer.part/.transfer.json state). Other suffixes are legitimate names.
    return "download_" + name.lstrip(".") if name.startswith(".") else name


def _validator(headers: httpx.Headers) -> str | None:
    etag = headers.get("etag")
    if etag and not etag.startswith("W/"):
        return etag
    return headers.get("last-modified")


def _read_state(path: Path) -> dict:
    try:
        value = json.loads(path.read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def download_direct(job: dict, folder: Path, stop: threading.Event,
                    progress: Callable[[dict], None], validate_url: Callable[[str], str],
                    proxy: str | None = None) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    partial, metadata = folder / ".transfer.part", folder / ".transfer.json"
    url = job["url"]
    rate = job.get("rate_limit") or 0
    with httpx.Client(timeout=httpx.Timeout(30, connect=15), proxy=proxy,
                      trust_env=False, follow_redirects=False) as client:
        for attempt in range(4):
            _check_stop(stop)
            state = _read_state(metadata)
            offset = partial.stat().st_size if partial.exists() else 0
            if state.get("url") != url or not state.get("validator"):
                offset = 0
            headers = {"Accept-Encoding": "identity", "User-Agent": "Dotrys/0.1"}
            if offset:
                headers.update(Range=f"bytes={offset}-", **{"If-Range": state["validator"]})
            response = None
            try:
                response = open_response(client, "GET", url, headers, validate_url)
                _check_stop(stop)
                if response.status_code == 416 and offset:
                    partial.unlink(missing_ok=True)
                    metadata.unlink(missing_ok=True)
                    raise httpx.ReadError("Resume range expired; restarting")
                response.raise_for_status()
                if response.headers.get("content-encoding", "identity") != "identity":
                    raise ValueError("Server ignored identity encoding; cannot safely resume this file")
                length = response.headers.get("content-length")
                expected = int(length) if length is not None else None
                total = expected
                final_url = str(response.url)
                if response.status_code == 206:
                    match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", response.headers.get("content-range", ""))
                    valid = match and int(match[1]) == offset and int(match[2]) >= offset
                    valid = valid and int(match[3]) > int(match[2])
                    valid = valid and (expected is None or expected == int(match[2]) - offset + 1)
                    valid = valid and (not offset or _validator(response.headers) == state.get("validator"))
                    # A redirect can point at a different resource between runs.
                    # Resource-scoped ETags are not unique across resources.
                    valid = valid and (not offset or state.get("final_url") == final_url)
                    if not valid:
                        partial.unlink(missing_ok=True)
                        metadata.unlink(missing_ok=True)
                        raise httpx.ReadError("Invalid resume response; restarting")
                    total = int(match[3])
                else:
                    offset = 0  # A 200 response to Range always replaces, never appends.
                name = _filename(response, job.get("filename"))
                state = {"url": url, "final_url": final_url, "filename": name,
                         "validator": _validator(response.headers), "total": total}
                downloaded, received, started = offset, 0, time.monotonic()
                # Open (and truncate when replacing) BEFORE persisting the new
                # validator. A crash must never leave old bytes labelled with a
                # validator for a different resource.
                with partial.open("ab" if offset else "wb") as output:
                    temporary = metadata.with_suffix(".tmp")
                    temporary.write_text(json.dumps(state))
                    temporary.replace(metadata)
                    progress({"title": name, "total": total, "downloaded": downloaded,
                              "status": "downloading", "speed": 0})
                    for chunk in response.iter_raw(chunk_size=65536):
                        _check_stop(stop)
                        output.write(chunk)
                        downloaded += len(chunk)
                        received += len(chunk)
                        elapsed = max(time.monotonic() - started, 0.001)
                        speed = received / elapsed
                        progress({"downloaded": downloaded, "total": total, "speed": speed,
                                  "eta": max(0, (total - downloaded) / speed) if total and speed else None})
                        if rate:
                            delay = received / rate - (time.monotonic() - started)
                            if delay > 0 and stop.wait(delay):
                                raise DownloadStopped()
                _check_stop(stop)
                if expected is not None and received != expected:
                    raise httpx.ReadError("Server closed the connection before the file was complete")
                if total is not None and downloaded != total:
                    raise httpx.ReadError("Server returned only part of the file; continuing")
                target = folder / name
                partial.replace(target)
                metadata.unlink(missing_ok=True)
                progress({"downloaded": downloaded, "total": downloaded, "speed": 0, "eta": None})
                return target
            except (httpx.TransportError, httpx.HTTPStatusError) as exc:
                retryable = not isinstance(exc, httpx.HTTPStatusError) or exc.response.status_code in {
                    408, 429, 500, 502, 503, 504,
                }
                if not retryable or attempt == 3:
                    raise
                if stop.wait(0.25 * 2**attempt):
                    raise DownloadStopped() from exc
            finally:
                if response is not None:
                    response.close()
    raise RuntimeError("Download ended without a result")


def probe_direct(url: str, validate_url: Callable[[str], str], proxy: str | None = None) -> dict:
    with httpx.Client(timeout=15, proxy=proxy, trust_env=False) as client:
        response = open_response(client, "GET", url, {"Accept-Encoding": "identity"}, validate_url)
        try:
            response.raise_for_status()
            length = response.headers.get("content-length")
            return {"title": _filename(response, None), "engine": "file",
                    "size": int(length) if length else None,
                    "content_type": response.headers.get("content-type", "unknown"),
                    "resumable": response.headers.get("accept-ranges") == "bytes"
                    and bool(_validator(response.headers))}
        finally:
            response.close()
