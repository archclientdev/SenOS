"""HTTP routes of the graphical installer."""

from __future__ import annotations

from pathlib import Path

from senos.installer.service import InstallerService
from senos.webui.server import Request, Response, WebApp

STATIC = Path(__file__).resolve().parent / "static"


def create_app(service: InstallerService, *, port: int = 0, token: str | None = None) -> WebApp:
    def state(_request: Request) -> Response:
        return 200, service.state()

    def preview(request: Request) -> Response:
        result = service.preview(request.body)
        return (422 if result["errors"] else 200), result

    def install(request: Request) -> Response:
        body = request.body
        if not isinstance(body, dict) or not isinstance(body.get("confirm"), str):
            return 400, {"error": "Thiếu cấu hình hoặc câu xác nhận"}
        errors = service.start(body.get("config"), body["confirm"])
        return (422, {"errors": errors}) if errors else (202, {"errors": {}})

    def progress(request: Request) -> Response:
        since = request.query.get("since", "0")
        return 200, service.progress.snapshot(int(since) if since.isdigit() else 0)

    def reboot(_request: Request) -> Response:
        errors = service.reboot()
        return (409, {"errors": errors}) if errors else (200, {"errors": {}})

    return WebApp(
        static_dirs=[STATIC],
        routes={
            ("GET", "/api/state"): state,
            ("POST", "/api/preview"): preview,
            ("POST", "/api/install"): install,
            ("GET", "/api/progress"): progress,
            ("POST", "/api/reboot"): reboot,
        },
        busy=lambda: service.busy,
        port=port,
        token=token,
    )
