"""The installer's behaviour, shared by the terminal and graphical front ends."""

from __future__ import annotations

import fcntl
import threading
import zoneinfo
from collections.abc import Callable
from pathlib import Path
from typing import IO, Any

from senos.common import hardware
from senos.common.runner import Runner
from senos.installer import preflight
from senos.installer.actions import Context
from senos.installer.config import (
    FILESYSTEMS,
    KEYBOARDS,
    LOCALES,
    InstallConfig,
    confirm_phrase,
    validate,
)
from senos.installer.disks import Disk, demo_disks, list_disks
from senos.installer.engine import Engine, Progress
from senos.installer.plan import PlanOptions, build_plan, layout_preview, read_packages

PACKAGE_DIR = "usr/share/senos/packages"
LOCK_PATH = Path("/run/senos-installer.lock")
LOG_PATH = Path("/var/log/senos-install.log")

# Used by --demo when the package lists of an image are not available.
_DEMO_PACKAGES = ("base", "linux-zen", "linux-firmware", "hyprland", "waybar", "kitty")


class InstallerService:
    def __init__(
        self,
        runner: Runner | None = None,
        *,
        demo: bool = False,
        source: Path = Path("/"),
        target: str = "/mnt/senos",
        demo_delay: float = 0.35,
        checks: Callable[[list[Disk]], list[preflight.Check]] | None = None,
        lock_path: Path = LOCK_PATH,
        log_path: Path = LOG_PATH,
        listener: Callable[[str], None] | None = None,
    ) -> None:
        self.runner = runner or Runner()
        self.demo = demo
        self.source = source
        self.target = target
        self.demo_delay = demo_delay
        self._checks = checks
        self._lock_path = lock_path
        self._log_path = log_path
        self.progress = Progress(listener)
        self._start_lock = threading.Lock()
        self._previewed: dict[str, tuple[str, int, str]] = {}
        self._worker: threading.Thread | None = None
        self._lock_file: IO[str] | None = None

    # -- information ------------------------------------------------------
    def disks(self) -> list[Disk]:
        return demo_disks() if self.demo else list_disks(self.runner)

    def checks(self, disks: list[Disk] | None = None) -> list[preflight.Check]:
        if self.demo:
            return preflight.demo_checks()
        found = self.disks() if disks is None else disks
        if self._checks:
            return self._checks(found)
        return preflight.run_checks(found, source=self.source)

    @property
    def busy(self) -> bool:
        return self.progress.phase == "running"

    def options(self) -> dict[str, Any]:
        nvidia = False if self.demo else "nvidia" in hardware.gpu_vendors(self.source)
        return {
            "filesystems": FILESYSTEMS,
            "locales": LOCALES,
            "keyboards": {key: value[0] for key, value in KEYBOARDS.items()},
            "timezones": sorted(zoneinfo.available_timezones()),
            "nvidiaDetected": nvidia,
        }

    def state(self) -> dict[str, Any]:
        disks = self.disks()
        return {
            "demo": self.demo,
            "phase": self.progress.phase,
            "disks": [disk.to_dict() for disk in disks],
            "checks": [check.to_dict() for check in self.checks(disks)],
            "options": self.options(),
        }

    def packages(self, config: InstallConfig) -> tuple[str, ...]:
        directory = self.source / PACKAGE_DIR
        if self.demo and not directory.is_dir():
            return _DEMO_PACKAGES
        return read_packages(directory, android=config.android, nvidia=config.nvidia)

    def _plan_options(self, config: InstallConfig) -> PlanOptions:
        return PlanOptions(
            packages=self.packages(config),
            target=self.target,
            live=self.demo or preflight.is_live_system(self.source),
            log_path=str(self._log_path),
        )

    # -- actions ----------------------------------------------------------
    def preview(self, data: Any) -> dict[str, Any]:
        """Validate choices and describe what an installation would do."""
        config = InstallConfig.from_dict(data)
        disks = self.disks()
        errors = validate(config, disks)
        if errors:
            return {"errors": errors}
        disk = next(item for item in disks if item.path == config.disk)
        steps = build_plan(config, disk, self._plan_options(config))
        self._previewed[disk.path] = disk.identity
        warnings = []
        if config.nvidia and config.android:
            warnings.append(
                "Waydroid chưa tăng tốc được trên driver NVIDIA. "
                "Android có thể không hiển thị trên card này."
            )
        if disk.removable or disk.transport == "usb":
            warnings.append("Bạn đang cài lên ổ gắn ngoài. Hãy kiểm tra kỹ đã chọn đúng ổ.")
        return {
            "errors": {},
            "phrase": confirm_phrase(disk),
            "disk": disk.to_dict(),
            "layout": layout_preview(disk, config.filesystem),
            "steps": [step.title for step in steps],
            "commands": [action.describe() for step in steps for action in step.actions],
            "warnings": warnings,
        }

    def start(self, data: Any, confirm: str, *, background: bool = True) -> dict[str, str]:
        """Start installing. Returns validation errors; empty means started."""
        with self._start_lock:
            if self.busy:
                return {"general": "Một quá trình cài đặt đang chạy"}
            if self.progress.phase == "done":
                return {"general": "SenOS đã được cài xong, hãy khởi động lại"}
            config = InstallConfig.from_dict(data)
            disks = self.disks()
            errors = validate(config, disks)
            if errors:
                return errors
            disk = next(item for item in disks if item.path == config.disk)
            if self._previewed.get(disk.path) != disk.identity:
                return {"disk": "Hãy xem lại bản tóm tắt trước khi cài"}
            if confirm != confirm_phrase(disk):
                return {"confirm": f"Hãy gõ chính xác: {confirm_phrase(disk)}"}
            failed = preflight.blocking(self.checks(disks))
            if failed:
                return {"general": "; ".join(f"{c.title}: {c.detail}" for c in failed)}
            try:
                steps = build_plan(config, disk, self._plan_options(config))
            except (OSError, ValueError) as exc:
                return {"general": f"Không lập được kế hoạch cài đặt: {exc}"}
            if not self.demo and not self._acquire_lock():
                return {"general": "Một trình cài đặt khác đang chạy trên máy này"}
            engine = Engine(
                steps,
                Context(self.runner, Path(self.target), self.source),
                self.progress,
                dry_run=self.demo,
                delay=self.demo_delay,
                log_path=self._log_path,
                secrets=(config.password,),
            )
            # Mark as running before returning so a second request cannot slip in.
            self.progress.begin(steps)
            if background:
                self._worker = threading.Thread(target=self._run, args=(engine,), daemon=False)
                self._worker.start()
            else:
                self._run(engine)
            return {}

    def _run(self, engine: Engine) -> None:
        try:
            engine.run()
        finally:
            self._release_lock()

    def wait(self) -> None:
        if self._worker:
            self._worker.join()

    def _acquire_lock(self) -> bool:
        handle = self._lock_path.open("w", encoding="utf-8")
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            return False
        self._lock_file = handle
        return True

    def _release_lock(self) -> None:
        if self._lock_file:
            self._lock_file.close()
            self._lock_file = None

    def reboot(self) -> dict[str, str]:
        if self.progress.phase != "done":
            return {"general": "Chỉ khởi động lại được sau khi cài xong"}
        if not self.demo:
            self.runner.run(("systemctl", "reboot"))
        return {}
