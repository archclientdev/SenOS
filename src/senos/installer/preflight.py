"""Checks that run before anything is changed."""

from __future__ import annotations

import os
import shutil
import socket
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from senos.common import hardware
from senos.installer.actions import MANIFEST_PATH
from senos.installer.disks import GIB, Disk

REQUIRED_TOOLS = (
    "arch-chroot",
    "blkid",
    "genfstab",
    "lsblk",
    "mkfs.btrfs",
    "mkfs.ext4",
    "mkfs.fat",
    "pacstrap",
    "sfdisk",
    "udevadm",
    "wipefs",
)
MIRROR_HOST = ("geo.mirror.pkgbuild.com", 443)


@dataclass(frozen=True)
class Check:
    id: str
    title: str
    status: str  # "ok", "warn" or "fail"
    detail: str = ""

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


def blocking(checks: Sequence[Check]) -> list[Check]:
    return [check for check in checks if check.status == "fail"]


def network_reachable(timeout: float = 4.0) -> bool:
    try:
        with socket.create_connection(MIRROR_HOST, timeout=timeout):
            return True
    except OSError:
        return False


def is_live_system(source: Path = Path("/")) -> bool:
    return (source / "run/archiso").is_dir()


def run_checks(
    disks: Sequence[Disk],
    *,
    source: Path = Path("/"),
    euid: Callable[[], int] = os.geteuid,
    which: Callable[[str], str | None] = shutil.which,
    online: Callable[[], bool] = network_reachable,
) -> list[Check]:
    checks: list[Check] = []

    def add(check_id: str, title: str, passed: bool, detail: str, level: str = "fail") -> None:
        checks.append(Check(check_id, title, "ok" if passed else level, "" if passed else detail))

    add("root", "Quyền quản trị", euid() == 0, "Hãy chạy trình cài đặt bằng sudo")
    add(
        "uefi",
        "Khởi động kiểu UEFI",
        hardware.is_uefi(source),
        "SenOS chỉ hỗ trợ UEFI. Hãy tắt chế độ CSM/Legacy trong BIOS",
    )
    missing = [tool for tool in REQUIRED_TOOLS if which(tool) is None]
    add("tools", "Công cụ cài đặt", not missing, "Thiếu: " + ", ".join(missing))
    add(
        "image",
        "Dữ liệu SenOS trên USB",
        (source / MANIFEST_PATH).is_file(),
        "Không tìm thấy manifest. Trình cài đặt phải chạy từ USB SenOS",
    )

    memory = hardware.memory_bytes(source)
    if memory < int(1.5 * GIB):
        checks.append(Check("memory", "Bộ nhớ RAM", "fail", "Cần ít nhất 2 GB RAM"))
    else:
        add(
            "memory",
            "Bộ nhớ RAM",
            memory >= int(3.5 * GIB),
            "Dưới 4 GB: Android sẽ chạy chậm",
            "warn",
        )

    add("network", "Kết nối Internet", online(), "Hãy cắm dây mạng hoặc kết nối Wi-Fi")
    add(
        "disk",
        "Ổ đĩa cài đặt",
        any(disk.eligible for disk in disks),
        "Không có ổ đĩa trống nào từ 32 GB",
    )

    battery = hardware.battery_percent(source)
    if battery is not None:
        percent, discharging = battery
        add(
            "power",
            "Nguồn điện",
            not (discharging and percent < 40),
            f"Pin còn {percent}%, hãy cắm sạc",
            "warn",
        )
    add(
        "live",
        "Môi trường USB",
        is_live_system(source),
        "Không phải phiên chạy từ USB",
        "warn",
    )
    return checks


def demo_checks() -> list[Check]:
    return [
        Check("root", "Quyền quản trị", "ok"),
        Check("uefi", "Khởi động kiểu UEFI", "ok"),
        Check("tools", "Công cụ cài đặt", "ok"),
        Check("image", "Dữ liệu SenOS trên USB", "ok"),
        Check("memory", "Bộ nhớ RAM", "ok"),
        Check("network", "Kết nối Internet", "ok"),
        Check("disk", "Ổ đĩa cài đặt", "ok"),
        Check("power", "Nguồn điện", "warn", "Pin còn 32%, hãy cắm sạc"),
    ]
