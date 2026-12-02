"""A thin, testable wrapper around the ``waydroid`` command."""

from __future__ import annotations

import shutil
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

from senos.common.runner import CommandError, Runner

CONFIG = Path("/var/lib/waydroid/waydroid.cfg")
Status = Callable[[str], None]


class AndroidError(RuntimeError):
    """The Android layer cannot do what was asked. The message is for the user."""


def parse_status(output: str) -> dict[str, str]:
    """Parse the ``Key:<tab>value`` lines of ``waydroid status``."""
    status: dict[str, str] = {}
    for line in output.splitlines():
        key, separator, value = line.partition(":")
        if separator and value.strip():
            status[key.strip()] = value.strip()
    return status


def parse_app_list(output: str) -> set[str]:
    """Return the package names printed by ``waydroid app list``."""
    packages: set[str] = set()
    for line in output.splitlines():
        key, separator, value = line.partition(":")
        if separator and key.strip() == "packageName":
            packages.add(value.strip())
    return packages


def _spawn_detached(argv: list[str]) -> subprocess.Popen[bytes]:
    return subprocess.Popen(
        argv,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


class Waydroid:
    def __init__(
        self,
        runner: Runner | None = None,
        *,
        config: Path = CONFIG,
        which: Callable[[str], str | None] = shutil.which,
        spawn: Callable[[list[str]], object] = _spawn_detached,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.runner = runner or Runner()
        self.config = config
        self._which = which
        self._spawn = spawn
        self._sleep = sleep
        self._clock = clock

    @property
    def installed(self) -> bool:
        return self._which("waydroid") is not None

    @property
    def initialized(self) -> bool:
        return self.config.is_file()

    def require_ready(self) -> None:
        if not self.installed:
            raise AndroidError("Máy chưa cài Waydroid. Chạy: sudo pacman -S waydroid android-tools")
        if not self.initialized:
            raise AndroidError("Android chưa được thiết lập. Chạy: sudo senos-android setup")

    def status(self) -> dict[str, str]:
        result = self.runner.run(("waydroid", "status"), check=False, timeout=30)
        return parse_status(result.combined)

    def session_running(self) -> bool:
        return self.status().get("Session") == "RUNNING"

    def ip_address(self) -> str:
        address = self.status().get("IP address", "")
        return "" if address.upper() == "UNKNOWN" else address

    def installed_packages(self) -> set[str]:
        result = self.runner.run(("waydroid", "app", "list"), check=False, timeout=30)
        return parse_app_list(result.stdout) if result.ok else set()

    def ensure_running(self, on_status: Status = lambda _: None, timeout: float = 180) -> None:
        """Start the user session if needed and wait until Android answers."""
        self.require_ready()
        deadline = self._clock() + timeout
        if not self.session_running():
            on_status("Đang khởi động Android...")
            self._spawn(["waydroid", "session", "start"])
        # The app list stays empty until Android's package service is up.
        while not (self.session_running() and self.installed_packages()):
            if self._clock() >= deadline:
                raise AndroidError(
                    "Android khởi động quá lâu. Kiểm tra: "
                    "systemctl status waydroid-container và senos-android doctor"
                )
            self._sleep(2)

    def install_apk(self, path: Path) -> None:
        self.runner.run(("waydroid", "app", "install", str(path)), timeout=600)

    def launch(self, package: str) -> None:
        self.ensure_running()
        self.runner.run(("waydroid", "app", "launch", package), timeout=60)

    def spawn(self, argv: list[str]) -> None:
        """Start a program that must not be waited for."""
        self._spawn(argv)

    def show_full_ui(self) -> None:
        self.ensure_running()
        self._spawn(["waydroid", "show-full-ui"])

    def stop(self) -> None:
        self.runner.run(("waydroid", "session", "stop"), timeout=60)

    def set_multi_windows(self, enabled: bool) -> None:
        """Show each Android app as its own window (applies after a restart)."""
        self.ensure_running()
        value = "true" if enabled else "false"
        self.runner.run(("waydroid", "prop", "set", "persist.waydroid.multi_windows", value))
        try:
            self.stop()
        except CommandError as exc:
            raise AndroidError(f"Đã đổi chế độ nhưng không dừng được phiên: {exc}") from exc
