"""Install split packages through Android's debug bridge."""

from __future__ import annotations

import ipaddress
import shutil
from collections.abc import Callable, Sequence
from pathlib import Path

from senos.android.waydroid import AndroidError
from senos.common.runner import Runner

ADB_PORT = 5555


class Adb:
    def __init__(
        self,
        runner: Runner | None = None,
        *,
        which: Callable[[str], str | None] = shutil.which,
    ) -> None:
        self.runner = runner or Runner()
        self._which = which

    @property
    def installed(self) -> bool:
        return self._which("adb") is not None

    def connect(self, address: str) -> str:
        """Connect to Waydroid and return the serial to use afterwards."""
        try:
            ipaddress.ip_address(address)
        except ValueError as exc:
            raise AndroidError("Chưa lấy được địa chỉ IP của Android") from exc
        serial = f"{address}:{ADB_PORT}"
        self.runner.run(("adb", "connect", serial), check=False, timeout=30)
        return serial

    def state(self, serial: str) -> str:
        """Return ``device``, ``unauthorized`` or ``unavailable``."""
        result = self.runner.run(("adb", "-s", serial, "get-state"), check=False, timeout=30)
        if result.ok and result.stdout.strip() == "device":
            return "device"
        return "unauthorized" if "unauthorized" in result.combined else "unavailable"

    def install(self, serial: str, apks: Sequence[Path]) -> None:
        verb = "install" if len(apks) == 1 else "install-multiple"
        result = self.runner.run(
            ("adb", "-s", serial, verb, "-r", *map(str, apks)), check=False, timeout=1800
        )
        if not result.ok or "Success" not in result.combined:
            lines = result.combined.strip().splitlines()
            reason = lines[-1] if lines else "không rõ nguyên nhân"
            raise AndroidError(f"Android từ chối cài ứng dụng: {reason}")

    def push_obb(self, serial: str, package: str, source: Path, filename: str) -> None:
        # package and filename are validated by senos.pkg.inspect before use.
        folder = f"/sdcard/Android/obb/{package}"
        self.runner.run(("adb", "-s", serial, "shell", "mkdir", "-p", folder), timeout=60)
        self.runner.run(
            ("adb", "-s", serial, "push", str(source), f"{folder}/{filename}"), timeout=3600
        )
