"""
Lightweight localhost HTTP server for serving large local assets (e.g. .glb/.gltf
3D models) to QWebEngineView without base64-encoding megabytes into data URIs.

Only files explicitly registered via `register_file(path)` are served, mapped by
a random per-file token, so nothing else on the filesystem is exposed.
"""
from __future__ import annotations

import http.server
import mimetypes
import secrets
import threading
from pathlib import Path
from typing import Dict

_MIME_OVERRIDES = {
    ".glb": "model/gltf-binary",
    ".gltf": "model/gltf+json",
    ".bin": "application/octet-stream",
}

_lock = threading.Lock()
_files: Dict[str, Path] = {}
_server: http.server.ThreadingHTTPServer | None = None
_port: int = 0


class _AssetHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        token = self.path.lstrip("/").split("?", 1)[0]
        with _lock:
            target = _files.get(token)
        if not target or not target.is_file():
            self.send_error(404, "Asset not found")
            return

        ext = target.suffix.lower()
        ctype = _MIME_OVERRIDES.get(ext) or mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        size = target.stat().st_size
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(size))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        with target.open("rb") as f:
            while True:
                chunk = f.read(65536)
                if not chunk:
                    break
                self.wfile.write(chunk)

    def log_message(self, format, *args):  # noqa: A002
        return


def _ensure_server() -> int:
    global _server, _port
    with _lock:
        if _server is not None:
            return _port
        _server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _AssetHandler)
        _port = _server.server_address[1]
        t = threading.Thread(target=_server.serve_forever, daemon=True, name="yamk-asset-server")
        t.start()
        return _port


def register_file(path: str | Path) -> str:
    """Register a local file and return its localhost HTTP URL."""
    p = Path(path).expanduser().resolve()
    if not p.is_file():
        raise FileNotFoundError(f"Asset file not found: {p}")
    port = _ensure_server()
    token = f"{secrets.token_urlsafe(12)}{p.suffix.lower()}"
    with _lock:
        # Keep registry bounded to avoid unbounded growth across a long session
        if len(_files) > 32:
            oldest = next(iter(_files))
            _files.pop(oldest, None)
        _files[token] = p
    return f"http://127.0.0.1:{port}/{token}"
