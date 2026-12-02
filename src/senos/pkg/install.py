"""Install an inspected package into Waydroid and report the truth about it."""

from __future__ import annotations

import os
import shutil
import tempfile
import time
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from senos.android.adb import Adb
from senos.android.waydroid import AndroidError, Waydroid
from senos.pkg.inspect import PackageError, PackageInfo, extract_member, select_apks

Status = Callable[[str, int], None]

ADB_HELP = (
    "Gói này cần ADB. Mở Android, vào Cài đặt > Giới thiệu, chạm 7 lần vào Số bản dựng, "
    "bật Gỡ lỗi USB trong Tùy chọn nhà phát triển, rồi bấm Cho phép khi Android hỏi và thử lại."
)


@dataclass(frozen=True)
class Outcome:
    confirmed: bool
    message: str


def cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "senos-pkg"


class PackageInstaller:
    def __init__(
        self,
        waydroid: Waydroid | None = None,
        adb: Adb | None = None,
        *,
        workdir: Path | None = None,
        sleep: Callable[[float], None] = time.sleep,
        confirm_attempts: int = 30,
    ) -> None:
        self.waydroid = waydroid or Waydroid()
        self.adb = adb or Adb(self.waydroid.runner)
        self.workdir = workdir or cache_dir()
        self._sleep = sleep
        self._attempts = confirm_attempts

    def install(self, info: PackageInfo, on_status: Status = lambda _m, _p: None) -> Outcome:
        self.waydroid.require_ready()
        on_status("Đang kết nối Android...", 5)
        self.waydroid.ensure_running(lambda message: on_status(message, 10))
        self.workdir.mkdir(parents=True, exist_ok=True)
        free = shutil.disk_usage(self.workdir).free
        if info.kind != "apk" and info.install_size * 1.1 > free:
            raise PackageError("Không đủ dung lượng trống để giải nén gói")
        with tempfile.TemporaryDirectory(prefix="install-", dir=self.workdir) as temporary:
            apks, obbs = self._unpack(info, Path(temporary), on_status)
            serial = self._ready_serial()
            if serial:
                return self._install_adb(serial, info, apks, obbs, on_status)
            if len(apks) == 1 and not obbs:
                return self._install_waydroid(info, apks[0], on_status)
        raise AndroidError(ADB_HELP)

    def _unpack(
        self, info: PackageInfo, folder: Path, on_status: Status
    ) -> tuple[list[Path], list[tuple[Path, str]]]:
        if info.kind == "apk":
            return [info.path.resolve()], []
        apks: list[Path] = []
        obbs: list[tuple[Path, str]] = []
        selected = select_apks(info)
        with zipfile.ZipFile(info.path) as archive:
            for index, entry in enumerate(selected):
                percent = 20 + 30 * index // len(selected)
                on_status(f"Đang giải nén phần {index + 1}/{len(selected)}", percent)
                destination = folder / f"{index:03d}.apk"
                extract_member(archive, entry.member, destination)
                apks.append(destination)
            for index, obb in enumerate(info.obbs):
                on_status(f"Đang giải nén dữ liệu {obb.filename}", 50)
                destination = folder / f"obb-{index}"
                extract_member(archive, obb.member, destination)
                obbs.append((destination, obb.filename))
        return apks, obbs

    def _ready_serial(self) -> str:
        if not self.adb.installed:
            return ""
        address = self.waydroid.ip_address()
        if not address:
            return ""
        serial = self.adb.connect(address)
        return serial if self.adb.state(serial) == "device" else ""

    def _install_adb(
        self,
        serial: str,
        info: PackageInfo,
        apks: list[Path],
        obbs: list[tuple[Path, str]],
        on_status: Status,
    ) -> Outcome:
        on_status("Android đang cài ứng dụng...", 60)
        self.adb.install(serial, apks)
        for index, (source, filename) in enumerate(obbs):
            on_status(f"Đang chép dữ liệu {index + 1}/{len(obbs)}", 85)
            self.adb.push_obb(serial, info.package, source, filename)
        on_status("Đã cài xong", 100)
        return Outcome(True, "Đã cài ứng dụng vào Android.")

    def _install_waydroid(self, info: PackageInfo, apk: Path, on_status: Status) -> Outcome:
        existed = info.package in self.waydroid.installed_packages()
        on_status("Android đang cài ứng dụng...", 60)
        self.waydroid.install_apk(apk)
        # "waydroid app install" returns before Android finishes and reports no
        # result, so only the appearance of a new package proves success.
        if not existed:
            for attempt in range(self._attempts):
                if info.package in self.waydroid.installed_packages():
                    on_status("Đã cài xong", 100)
                    return Outcome(True, "Đã cài ứng dụng vào Android.")
                on_status("Đang chờ Android xác nhận...", 60 + attempt * 39 // self._attempts)
                self._sleep(2)
        on_status("Đã gửi tới Android", 100)
        reason = (
            "Ứng dụng đã có sẵn nên không tự xác nhận được bản cập nhật."
            if existed
            else "Android chưa báo ứng dụng xuất hiện."
        )
        message = f"Đã gửi tệp cài đặt tới Android. {reason} Hãy kiểm tra trong Android."
        return Outcome(False, message)
