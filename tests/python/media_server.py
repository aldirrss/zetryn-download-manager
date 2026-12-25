"""Local HTTP server with ranges, throttling, and scripted failures."""

import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TYPES = {".m3u8": "application/vnd.apple.mpegurl", ".ts": "video/mp2t", ".mp4": "video/mp4",
         ".html": "text/html"}


class MediaServer:
    def __init__(self, folder: Path):
        self.folder = folder
        self.requests: list[tuple[str, dict]] = []
        self.status: dict[str, int] = {}      # path -> forced status
        self.cut: set[str] = set()            # paths whose connection drops halfway
        self.delay = 0.0                      # seconds per 64 KiB
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_HEAD(self):
                self.serve(False)

            def do_GET(self):
                self.serve(True)

            def serve(self, body):
                path = self.path.split("?")[0]
                owner.requests.append((path, dict(self.headers)))
                file = owner.folder / path.lstrip("/")
                status = owner.status.get(path) or (200 if file.is_file() else 404)
                if status != 200:
                    self.send_response(status)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                data = file.read_bytes()
                total, start = len(data), 0
                match = re.match(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
                if match:
                    start = int(match[1])
                    data = data[start:int(match[2]) + 1 if match[2] else None]
                self.send_response(206 if match else 200)
                self.send_header("Content-Type", TYPES.get(file.suffix, "application/octet-stream"))
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Accept-Ranges", "bytes")
                if match:
                    self.send_header("Content-Range", f"bytes {start}-{start + len(data) - 1}/{total}")
                self.end_headers()
                if not body:
                    return
                if path in owner.cut:
                    self.wfile.write(data[:len(data) // 2])
                    self.close_connection = True
                    return
                try:
                    for offset in range(0, len(data), 65536):
                        self.wfile.write(data[offset:offset + 65536])
                        if owner.delay:
                            time.sleep(owner.delay)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.httpd.server_port}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()
