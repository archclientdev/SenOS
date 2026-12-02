"""The user's choices and the rules they must satisfy."""

from __future__ import annotations

import re
import zoneinfo
from collections.abc import Sequence
from dataclasses import dataclass, field, fields
from typing import Any

from senos.installer.disks import Disk

FILESYSTEMS = {
    "ext4": "ext4, ổn định và đơn giản",
    "btrfs": "Btrfs, nén dữ liệu và hỗ trợ snapshot",
}

LOCALES = {
    "vi_VN.UTF-8": "Tiếng Việt",
    "en_US.UTF-8": "English (US)",
    "en_GB.UTF-8": "English (UK)",
    "ja_JP.UTF-8": "日本語",
    "ko_KR.UTF-8": "한국어",
    "zh_CN.UTF-8": "简体中文",
    "fr_FR.UTF-8": "Français",
    "de_DE.UTF-8": "Deutsch",
}

# XKB layout -> (label, console keymap)
KEYBOARDS = {
    "us": ("US (gõ tiếng Việt bằng Unikey)", "us"),
    "gb": ("Anh", "uk"),
    "fr": ("Pháp", "fr"),
    "de": ("Đức", "de"),
    "es": ("Tây Ban Nha", "es"),
    "jp": ("Nhật", "jp106"),
}

_USERNAME = re.compile(r"[a-z_][a-z0-9_-]{0,31}")
_HOSTNAME = re.compile(r"(?!-)[A-Za-z0-9-]{1,63}(?<!-)")
_TIMEZONE = re.compile(r"[A-Za-z0-9_+-]+(/[A-Za-z0-9_+-]+)*")

# Names already taken by an account or group on a fresh Arch system.
RESERVED_NAMES = frozenset(
    """root bin daemon sys adm tty disk lp mail kmem wheel log uucp utmp games ftp
    http nobody users dbus smmsp proc locate rfkill optical storage scanner power
    network video audio input kvm render sgx floppy tape lock render greeter git
    uuidd polkitd avahi colord rtkit geoclue nvidia-persistenced tss sddm gdm
    waydroid systemd clock empower""".split()  # noqa: SIM905
)


def _has_control(text: str) -> bool:
    return any(ord(char) < 32 or ord(char) == 127 for char in text)


@dataclass(frozen=True)
class InstallConfig:
    disk: str
    username: str
    password: str = field(repr=False)
    hostname: str = "senos"
    full_name: str = ""
    filesystem: str = "ext4"
    timezone: str = "Asia/Ho_Chi_Minh"
    locale: str = "vi_VN.UTF-8"
    keyboard: str = "us"
    nvidia: bool = False
    android: bool = True

    @classmethod
    def from_dict(cls, data: Any) -> InstallConfig:
        """Build a config from untrusted JSON, rejecting wrong types."""
        if not isinstance(data, dict):
            raise ValueError("Cấu hình phải là một đối tượng JSON")
        values: dict[str, Any] = {}
        for item in fields(cls):
            if item.name not in data:
                continue
            expected = bool if item.type == "bool" else str
            value = data[item.name]
            if type(value) is not expected:
                raise ValueError(f"Trường '{item.name}' sai kiểu dữ liệu")
            values[item.name] = value
        for required in ("disk", "username", "password"):
            values.setdefault(required, "")
        return cls(**values)


def confirm_phrase(disk: Disk) -> str:
    """The exact text a person must type before ``disk`` is erased."""
    return f"CAI SENOS {disk.name}"


def validate(config: InstallConfig, disks: Sequence[Disk]) -> dict[str, str]:
    """Return ``{field: message}`` for every invalid choice (empty when valid)."""
    errors: dict[str, str] = {}

    selected = next((disk for disk in disks if disk.path == config.disk), None)
    if selected is None:
        errors["disk"] = "Hãy chọn một ổ đĩa trong danh sách"
    elif not selected.eligible:
        errors["disk"] = "Ổ đĩa này không thể dùng để cài đặt"

    name = config.username
    if not _USERNAME.fullmatch(name):
        errors["username"] = (
            "Tên đăng nhập bắt đầu bằng chữ thường, chỉ gồm chữ không dấu, số, - và _"
        )
    elif name in RESERVED_NAMES or name.startswith("systemd-"):
        errors["username"] = "Tên này đã được hệ thống sử dụng, hãy chọn tên khác"

    if len(config.password) < 6:
        errors["password"] = "Mật khẩu cần ít nhất 6 ký tự"
    elif len(config.password) > 256 or _has_control(config.password):
        errors["password"] = "Mật khẩu quá dài hoặc chứa ký tự điều khiển"

    full_name = config.full_name
    if len(full_name) > 64 or _has_control(full_name) or any(c in ":,=" for c in full_name):
        errors["full_name"] = "Tên hiển thị tối đa 64 ký tự, không chứa : , ="

    if not _HOSTNAME.fullmatch(config.hostname):
        errors["hostname"] = "Tên máy chỉ gồm chữ không dấu, số và dấu gạch nối"

    if config.filesystem not in FILESYSTEMS:
        errors["filesystem"] = "Hệ thống tệp không được hỗ trợ"
    if config.locale not in LOCALES:
        errors["locale"] = "Ngôn ngữ không được hỗ trợ"
    if config.keyboard not in KEYBOARDS:
        errors["keyboard"] = "Bố cục bàn phím không được hỗ trợ"
    if not _TIMEZONE.fullmatch(config.timezone) or (
        config.timezone not in zoneinfo.available_timezones()
    ):
        errors["timezone"] = "Múi giờ không hợp lệ"

    return errors
