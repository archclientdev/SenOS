"""The "do you want to install this app?" window."""

from __future__ import annotations

import base64
import threading
from pathlib import Path
from typing import Any

from senos.android.waydroid import AndroidError
from senos.common.runner import CommandError
from senos.pkg.inspect import PackageError, PackageInfo, inspect, select_apks, warnings_for
from senos.pkg.install import PackageInstaller, cache_dir
from senos.webui.server import Request, Response, WebApp

STATIC = Path(__file__).resolve().parent / "static"


def describe(info: PackageInfo) -> dict[str, Any]:
    icon = ""
    if info.icon:
        icon = "data:image/png;base64," + base64.b64encode(info.icon).decode("ascii")
    return {
        "file": info.path.name,
        "kind": info.kind.upper(),
        "package": info.package,
        "label": info.label,
        "version": info.version_name,
        "size": info.install_size,
        "minSdk": info.min_sdk,
        "abis": list(info.abis),
        "parts": len(select_apks(info)),
        "obbs": [obb.filename for obb in info.obbs],
        "permissions": list(info.permissions),
        "warnings": warnings_for(info),
        "icon": icon,
    }


class PackageService:
    def __init__(self, path: Path, installer: PackageInstaller | None = None) -> None:
        self.installer = installer or PackageInstaller()
        self._lock = threading.Lock()
        self._worker: threading.Thread | None = None
        self.info: PackageInfo | None = None
        self.load_error = ""
        self.state: dict[str, Any] = {"phase": "idle", "percent": 0, "message": ""}
        try:
            self.info = inspect(path, cache_dir())
        except (PackageError, OSError) as exc:
            self.load_error = str(exc)

    @property
    def busy(self) -> bool:
        return bool(self.state["phase"] == "running")

    def _set(self, phase: str, message: str, percent: int) -> None:
        self.state = {"phase": phase, "message": message, "percent": percent}

    def start(self) -> str:
        """Begin installing. Returns an error message, or empty when started."""
        with self._lock:
            if self.info is None:
                return self.load_error
            if self.busy:
                return "Đang cài đặt"
            self._set("running", "Đang chuẩn bị...", 1)
            self._worker = threading.Thread(target=self._run, daemon=False)
            self._worker.start()
            return ""

    def _run(self) -> None:
        assert self.info is not None
        try:
            outcome = self.installer.install(
                self.info, lambda message, percent: self._set("running", message, percent)
            )
        except (AndroidError, PackageError, CommandError, OSError) as exc:
            self._set("failed", str(exc), 0)
        except Exception as exc:  # never leave the window waiting forever
            self._set("failed", f"Lỗi không mong đợi: {exc}", 0)
        else:
            self._set("done" if outcome.confirmed else "unconfirmed", outcome.message, 100)

    def wait(self) -> None:
        if self._worker:
            self._worker.join()

    def launch(self) -> str:
        if self.info is None or self.state["phase"] not in ("done", "unconfirmed"):
            return "Ứng dụng chưa được cài"
        try:
            self.installer.waydroid.launch(self.info.package)
        except (AndroidError, CommandError, OSError) as exc:
            return str(exc)
        return ""


def create_app(service: PackageService, *, port: int = 0, token: str | None = None) -> WebApp:
    def package(_request: Request) -> Response:
        if service.info is None:
            return 200, {"error": service.load_error}
        return 200, {"package": describe(service.info)}

    def install(_request: Request) -> Response:
        error = service.start()
        return (409, {"error": error}) if error else (202, {})

    def progress(_request: Request) -> Response:
        return 200, service.state

    def launch(_request: Request) -> Response:
        error = service.launch()
        return (409, {"error": error}) if error else (200, {})

    return WebApp(
        static_dirs=[STATIC],
        routes={
            ("GET", "/api/package"): package,
            ("POST", "/api/install"): install,
            ("GET", "/api/progress"): progress,
            ("POST", "/api/launch"): launch,
        },
        busy=lambda: service.busy,
        port=port,
        token=token,
    )
