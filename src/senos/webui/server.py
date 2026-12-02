"""Serve one SenOS app to one local browser window.

The installer's back end runs as root, so the server is deliberately strict:

* it listens on the loopback address only, on a random port;
* every API call needs a random token that only the launching process learns;
* the ``Host`` header is checked to defeat DNS rebinding;
* cross-origin requests and non-JSON bodies are refused;
* only files from fixed directories with plain names are served.
"""

from __future__ import annotations

import hmac
import json
import re
import secrets
import sys
import threading
import time
import traceback
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

SHARED_STATIC = Path(__file__).resolve().parent / "static"
MAX_BODY = 64 * 1024
_ASSET_NAME = re.compile(r"[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)+")
_CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
}
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data:; object-src 'none'; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


@dataclass(frozen=True)
class Request:
    query: Mapping[str, str]
    body: Any = None


Response = tuple[int, Any]
Route = Callable[[Request], Response]


class WebApp:
    def __init__(
        self,
        *,
        static_dirs: Sequence[Path],
        routes: Mapping[tuple[str, str], Route],
        busy: Callable[[], bool] = lambda: False,
        idle_timeout: float = 180.0,
        startup_timeout: float = 120.0,
        port: int = 0,
        token: str | None = None,
    ) -> None:
        self.static_dirs = [*static_dirs, SHARED_STATIC]
        self.routes = dict(routes)
        self.routes.setdefault(("POST", "/api/ping"), lambda _request: (200, {"ok": True}))
        self.busy = busy
        self.idle_timeout = idle_timeout
        self.startup_timeout = startup_timeout
        self.token = token or secrets.token_urlsafe(32)
        self._started = time.monotonic()
        self._last_seen: float | None = None
        self.server = ThreadingHTTPServer(("127.0.0.1", port), self._handler_class())
        self.server.daemon_threads = True

    @property
    def port(self) -> int:
        return self.server.server_address[1]

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/"

    def allowed_hosts(self) -> set[str]:
        return {f"127.0.0.1:{self.port}", f"localhost:{self.port}"}

    def touch(self) -> None:
        self._last_seen = time.monotonic()

    def expired(self, now: float | None = None) -> bool:
        """True once no window is using the app and no work is running."""
        if self.busy():
            return False
        now = time.monotonic() if now is None else now
        if self._last_seen is None:
            return now - self._started > self.startup_timeout
        return now - self._last_seen > self.idle_timeout

    def serve(self, *, exit_when_idle: bool = True) -> None:
        stop = threading.Event()

        def watchdog() -> None:
            was_busy = False
            while not stop.wait(2.0):
                if self.busy():
                    was_busy = True
                elif was_busy:
                    # Give the window a full idle period after long work ends.
                    was_busy = False
                    self.touch()
                if self.expired():
                    self.server.shutdown()
                    return

        if exit_when_idle:
            threading.Thread(target=watchdog, daemon=True).start()
        try:
            self.server.serve_forever(poll_interval=0.25)
        finally:
            stop.set()
            self.server.server_close()

    def find_asset(self, name: str) -> Path | None:
        if not _ASSET_NAME.fullmatch(name) or Path(name).suffix not in _CONTENT_TYPES:
            return None
        for directory in self.static_dirs:
            candidate = directory / name
            if candidate.is_file():
                return candidate
        return None

    def _handler_class(self) -> type[BaseHTTPRequestHandler]:
        app = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "SenOS"
            sys_version = ""
            timeout = 30

            def log_message(self, format: str, *args: Any) -> None:
                pass  # requests carry no useful information and may repeat often

            def do_GET(self) -> None:
                self._dispatch("GET")

            def do_POST(self) -> None:
                self._dispatch("POST")

            def _send(self, status: int, content_type: str, payload: bytes) -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(payload)))
                for key, value in SECURITY_HEADERS.items():
                    self.send_header(key, value)
                self.end_headers()
                self.wfile.write(payload)

            def _json(self, status: int, body: Any) -> None:
                payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
                self._send(status, "application/json; charset=utf-8", payload)

            def _error(self, status: HTTPStatus, message: str) -> None:
                self._json(status, {"error": message})

            def _dispatch(self, method: str) -> None:
                try:
                    host = self.headers.get("Host", "")
                    if host not in app.allowed_hosts():
                        self._error(HTTPStatus.FORBIDDEN, "Host không hợp lệ")
                        return
                    parts = urlsplit(self.path)
                    if parts.path.startswith("/api/"):
                        self._api(method, parts.path, parts.query, host)
                    elif method == "GET":
                        self._asset(parts.path)
                    else:
                        self._error(HTTPStatus.NOT_FOUND, "Không tìm thấy")
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def _asset(self, path: str) -> None:
                if path == "/":
                    name = "index.html"
                elif path.startswith("/assets/"):
                    name = path[len("/assets/") :]
                else:
                    name = ""
                asset = app.find_asset(name) if name else None
                if asset is None:
                    self._error(HTTPStatus.NOT_FOUND, "Không tìm thấy")
                    return
                self._send(200, _CONTENT_TYPES[asset.suffix], asset.read_bytes())

            def _api(self, method: str, path: str, query: str, host: str) -> None:
                supplied = self.headers.get("X-SenOS-Token", "")
                if not hmac.compare_digest(supplied.encode(), app.token.encode()):
                    self._error(HTTPStatus.FORBIDDEN, "Thiếu hoặc sai mã phiên")
                    return
                origin = self.headers.get("Origin")
                if origin is not None and origin != f"http://{host}":
                    self._error(HTTPStatus.FORBIDDEN, "Nguồn yêu cầu không hợp lệ")
                    return
                route = app.routes.get((method, path))
                if route is None:
                    self._error(HTTPStatus.NOT_FOUND, "Không tìm thấy")
                    return
                body = None
                if method == "POST":
                    content_type = self.headers.get("Content-Type", "")
                    if content_type.split(";")[0].strip() != "application/json":
                        self._error(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "Chỉ nhận JSON")
                        return
                    length_text = self.headers.get("Content-Length", "")
                    if not length_text.isdigit() or int(length_text) > MAX_BODY:
                        self._error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "Yêu cầu quá lớn")
                        return
                    try:
                        body = json.loads(self.rfile.read(int(length_text)) or b"{}")
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        self._error(HTTPStatus.BAD_REQUEST, "JSON không hợp lệ")
                        return
                app.touch()
                values = {key: items[-1] for key, items in parse_qs(query).items()}
                try:
                    status, result = route(Request(values, body))
                except ValueError as exc:
                    status, result = HTTPStatus.BAD_REQUEST, {"error": str(exc)}
                except Exception as exc:  # report the failure instead of dropping it
                    traceback.print_exc(file=sys.stderr)
                    status, result = HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)}
                self._json(status, result)

        return Handler
