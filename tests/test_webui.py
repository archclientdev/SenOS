"""The local web server is the boundary in front of a root process."""

from __future__ import annotations

import http.client
import json
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

from senos.installer.service import InstallerService
from senos.installer.web import create_app
from senos.webui import browser
from senos.webui.server import MAX_BODY, WebApp

TOKEN = "test-token"
DATA = {"disk": "/dev/nvme0n1", "username": "sen", "password": "matkhau-123"}


@pytest.fixture
def app() -> Iterator[WebApp]:
    application = create_app(InstallerService(demo=True, demo_delay=0), token=TOKEN)
    thread = threading.Thread(
        target=application.serve, kwargs={"exit_when_idle": False}, daemon=True
    )
    thread.start()
    yield application
    application.server.shutdown()
    thread.join(timeout=5)


def request(
    app: WebApp,
    method: str,
    path: str,
    *,
    body: object = None,
    token: str | None = TOKEN,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], bytes]:
    connection = http.client.HTTPConnection("127.0.0.1", app.port, timeout=5)
    sent = {} if token is None else {"X-SenOS-Token": token}
    payload = None
    if body is not None:
        payload = body if isinstance(body, bytes) else json.dumps(body).encode()
        sent["Content-Type"] = "application/json"
    sent.update(headers or {})
    try:
        connection.request(method, path, body=payload, headers=sent)
        response = connection.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        connection.close()


def test_listens_on_loopback_only(app: WebApp) -> None:
    assert app.server.server_address[0] == "127.0.0.1"


def test_pages_carry_security_headers(app: WebApp) -> None:
    status, headers, body = request(app, "GET", "/", token=None)
    assert status == 200 and b"<html" in body
    assert "default-src 'self'" in headers["Content-Security-Policy"]
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert TOKEN.encode() not in body


def test_every_referenced_asset_exists(app: WebApp) -> None:
    import re

    _, _, page = request(app, "GET", "/", token=None)
    assets = re.findall(rb'(?:href|src)="(/assets/[^"]+)"', page)
    assert assets
    for asset in assets:
        assert request(app, "GET", asset.decode(), token=None)[0] == 200, asset


@pytest.mark.parametrize(
    "path",
    [
        "/assets/../server.py",
        "/assets/%2e%2e/server.py",
        "/assets/..%2fserver.py",
        "/assets//etc/passwd",
        "/assets/server.py",
        "/assets/.hidden.js",
        "/server.py",
        "/etc/passwd",
    ],
)
def test_only_known_assets_are_served(app: WebApp, path: str) -> None:
    assert request(app, "GET", path, token=None)[0] == 404


@pytest.mark.parametrize("token", [None, "", "wrong", TOKEN + "x"])
@pytest.mark.parametrize(
    ("method", "path"),
    [("GET", "/api/state"), ("POST", "/api/preview"), ("POST", "/api/install"),
     ("GET", "/api/progress"), ("POST", "/api/reboot")],
)  # fmt: skip
def test_every_api_route_needs_the_token(
    app: WebApp, method: str, path: str, token: str | None
) -> None:
    body = {} if method == "POST" else None
    assert request(app, method, path, body=body, token=token)[0] == 403


@pytest.mark.parametrize("host", ["evil.example", "127.0.0.1", "127.0.0.1:1", "[::1]:80"])
def test_foreign_host_header_is_refused(app: WebApp, host: str) -> None:
    for path in ("/", "/api/state"):
        assert request(app, "GET", path, headers={"Host": host})[0] == 403


@pytest.mark.parametrize("origin", ["null", "https://evil.example", "http://127.0.0.1:1"])
def test_cross_origin_requests_are_refused(app: WebApp, origin: str) -> None:
    assert request(app, "POST", "/api/ping", body={}, headers={"Origin": origin})[0] == 403


def test_same_origin_is_accepted(app: WebApp) -> None:
    origin = f"http://127.0.0.1:{app.port}"
    assert request(app, "POST", "/api/ping", body={}, headers={"Origin": origin})[0] == 200


def test_body_rules(app: WebApp) -> None:
    form = {"Content-Type": "application/x-www-form-urlencoded"}
    assert request(app, "POST", "/api/install", body=b"a=1", headers=form)[0] == 415
    assert request(app, "POST", "/api/preview", body=b"{oops")[0] == 400
    huge = b'"' + b"a" * MAX_BODY + b'"'
    assert request(app, "POST", "/api/preview", body=huge)[0] in (413,)
    assert request(app, "POST", "/api/preview", body=[1])[0] == 400
    assert request(app, "POST", "/api/install", body={"config": DATA})[0] == 400


def test_unknown_route_and_method(app: WebApp) -> None:
    assert request(app, "GET", "/api/nothing")[0] == 404
    assert request(app, "GET", "/api/install")[0] == 404
    assert request(app, "PUT", "/api/state")[0] == 501


def test_installation_over_http(app: WebApp) -> None:
    install = {"config": DATA, "confirm": "CAI SENOS nvme0n1"}
    assert request(app, "POST", "/api/install", body=install)[0] == 422  # no preview yet
    status, _, body = request(app, "POST", "/api/preview", body=DATA)
    assert status == 200 and b"matkhau-123" not in body
    assert request(app, "POST", "/api/preview", body={**DATA, "username": "X"})[0] == 422
    assert request(app, "POST", "/api/reboot", body={})[0] == 409
    assert request(app, "POST", "/api/install", body=install)[0] == 202
    for _ in range(200):
        _, _, body = request(app, "GET", "/api/progress?since=0")
        if json.loads(body)["phase"] == "done":
            break
        threading.Event().wait(0.05)
    assert json.loads(body)["phase"] == "done" and b"matkhau-123" not in body
    assert request(app, "POST", "/api/reboot", body={})[0] == 200


def test_server_expires_only_when_idle() -> None:
    busy = [False]
    app = WebApp(static_dirs=[], routes={}, busy=lambda: busy[0], idle_timeout=10)
    try:
        assert not app.expired(app._started + 1)
        assert app.expired(app._started + 10_000)
        app.touch()
        assert not app.expired()
        assert app.expired(app._last_seen + 11)  # type: ignore[operator]
        busy[0] = True
        assert not app.expired(app._started + 10_000)
    finally:
        app.server.server_close()


def test_tokens_are_random() -> None:
    first, second = WebApp(static_dirs=[], routes={}), WebApp(static_dirs=[], routes={})
    assert first.token != second.token and len(first.token) >= 40
    first.server.server_close()
    second.server.server_close()


def test_browser_gets_the_token_through_a_private_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, object] = {}

    def fake_run(command: list[str], **_kwargs: object) -> object:
        page = Path(command[1].removeprefix("--app=file://"))
        seen.update(command=command, mode=page.stat().st_mode & 0o777, text=page.read_text())
        return type("Done", (), {"returncode": 0})()

    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setattr(browser, "find_browser", lambda which=None: "/usr/bin/chromium")
    monkeypatch.setattr(browser.subprocess, "run", fake_run)
    assert browser.show_window("http://127.0.0.1:9/", "SECRET-TOKEN", "senos-x") == 0
    assert seen["mode"] == 0o600 and "SECRET-TOKEN" in str(seen["text"])
    assert not any("SECRET-TOKEN" in part for part in seen["command"])  # type: ignore[union-attr]
    assert list((tmp_path / "senos").iterdir()) == []


def test_bootstrap_page_escapes_markup(tmp_path: Path) -> None:
    page = browser.write_bootstrap(tmp_path, "http://x/", "</script><script>alert(1)")
    assert page.read_text().count("</script>") == 1
