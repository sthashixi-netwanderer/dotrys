import base64
import shutil
import subprocess
import threading
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

PAYLOAD = bytes(range(256)) * 8192
TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


@pytest.fixture
def http_source(tmp_path):
    counts = Counter()
    requests = []
    redirect = {"target": "/v1"}
    video = tmp_path / "fixture.mp4"
    if shutil.which("ffmpeg"):
        subprocess.run([
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
            "color=c=blue:s=160x90:d=1", "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
            "-c:v", "mpeg4", "-c:a", "aac", "-shortest", str(video),
        ], check=True, timeout=15)

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def handle(self):
            try:
                super().handle()
            except (ConnectionResetError, BrokenPipeError):
                pass  # Pausing a streaming client deliberately resets the connection.

        def do_HEAD(self):
            self.do_GET(head=True)

        def do_GET(self, head=False):
            path = self.path.split("?")[0]
            counts[path] += 1
            requests.append((path, dict(self.headers)))
            if path == "/redirect":
                self.send_response(302)
                self.send_header("Location", "/file")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if path == "/hop":
                self.send_response(302)
                self.send_header("Location", redirect["target"])
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if path == "/loop":
                self.send_response(302)
                self.send_header("Location", "/loop")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if path == "/retry" and counts[path] == 1:
                self.send_response(503)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if path == "/missing":
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if path == "/unavailable" or (path == "/flaky" and counts[path] <= 4):
                self.send_response(503)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if path == "/hang":
                time.sleep(3)
            data = PAYLOAD
            content_type = "application/octet-stream"
            if path == "/thumb.png":
                data = TINY_PNG
                content_type = "image/png"
            if path == "/v2":
                data = PAYLOAD[::-1]
            if path == "/watch":
                data = b'<html><head><title>Dotrys fixture</title><meta property="og:image" content="/thumb.png"></head><body><video controls src="/video.mp4"></video></body></html>'
                content_type = "text/html"
            if path == "/playlist":
                data = b'<html><head><title>Dotrys playlist</title></head><body><video src="/video.mp4"></video><video src="/video2.mp4"></video></body></html>'
                content_type = "text/html"
            if path in {"/video.mp4", "/video2.mp4"}:
                data = video.read_bytes() if video.exists() else b"no ffmpeg"
                content_type = "video/mp4"
            offset = 0
            range_requested = self.headers.get("Range")
            if range_requested and path not in {"/ignored", "/changed"}:
                offset = int(range_requested.split("=")[1].split("-")[0])
            if offset and path == "/range-expired":
                self.send_response(416)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(206 if offset else 200)
            self.send_header("Content-Type", content_type)
            if path != "/no-validator":
                self.send_header("ETag", '"same"' if path in {"/v1", "/v2"} else '"new"' if path in {"/changed", "/changed-range"} else '"fixture"')
            self.send_header("Accept-Ranges", "bytes")
            if path == "/file":
                self.send_header("Content-Disposition", 'attachment; filename="../../sample.bin"')
            if offset:
                start = offset + 7 if path == "/bad-range" else offset
                self.send_header("Content-Range", f"bytes {start}-{len(data)-1}/{len(data)}")
            body = data[offset:]
            if path == "/unknown":
                self.send_header("Connection", "close")
                self.close_connection = True
            else:
                self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if head:
                return
            if path == "/truncated" and counts[path] == 1:
                body = body[:100000]
                self.close_connection = True
            try:
                for i in range(0, len(body), 16384):
                    self.wfile.write(body[i:i+16384])
                    self.wfile.flush()
                    if path == "/slow":
                        time.sleep(0.008)
            except (BrokenPipeError, ConnectionResetError):
                pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield {"url": f"http://127.0.0.1:{server.server_port}", "counts": counts,
           "requests": requests, "payload": PAYLOAD, "video": video, "redirect": redirect,
           "image": TINY_PNG}
    server.shutdown()
    server.server_close()
    thread.join(timeout=3)
