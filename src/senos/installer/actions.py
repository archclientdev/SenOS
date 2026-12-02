"""The individual operations an installation plan is made of.

Each action can describe itself (for the review screen, the log and dry runs)
and execute itself. Nothing here runs until the engine calls ``execute``.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from senos.common.runner import LineSink, Runner
from senos.installer.disks import list_disks

MANIFEST_PATH = "usr/share/senos/manifest.json"
INSTALLED_OVERLAY = "usr/share/senos/installed"
_UUID = re.compile(r"[0-9A-Fa-f-]{4,64}")


class InstallError(RuntimeError):
    """The installation cannot continue safely."""


@dataclass
class Context:
    runner: Runner
    target: Path
    source: Path = Path("/")


class Action(Protocol):
    @property
    def optional(self) -> bool:
        """Whether the installation may continue if this action fails."""

    def describe(self) -> str: ...

    def execute(self, ctx: Context, on_line: LineSink) -> None: ...


def inside(root: Path, relative: str) -> Path:
    """Join ``relative`` onto ``root`` and refuse anything that escapes it.

    An absolute symlink inside the target system would otherwise make a write
    land on the running system.
    """
    pure = Path(relative)
    if pure.is_absolute() or ".." in pure.parts:
        raise InstallError(f"Đường dẫn không hợp lệ: {relative}")
    destination = root / pure
    real_root = root.resolve()
    if not destination.parent.resolve().is_relative_to(real_root):
        raise InstallError(f"Đường dẫn thoát khỏi hệ thống đích: {relative}")
    return destination


def _replace_file(destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.is_symlink():
        destination.unlink()


@dataclass(frozen=True)
class Command:
    argv: tuple[str, ...]
    input_text: str | None = field(default=None, repr=False)
    secret: bool = False
    optional: bool = False
    timeout: float | None = None

    def describe(self) -> str:
        text = "$ " + shlex.join(self.argv)
        if self.secret:
            text += "  (dữ liệu nhạy cảm được ẩn)"
        return text

    def execute(self, ctx: Context, on_line: LineSink) -> None:
        ctx.runner.run(self.argv, input_text=self.input_text, on_line=on_line, timeout=self.timeout)


@dataclass(frozen=True)
class VerifyDisk:
    """Last check before erasing: the disk is still the one that was chosen."""

    identity: tuple[str, int, str]
    optional: bool = False

    def describe(self) -> str:
        return f"Kiểm tra lại ổ đĩa {self.identity[0]}"

    def execute(self, ctx: Context, on_line: LineSink) -> None:
        for disk in list_disks(ctx.runner):
            if disk.identity == self.identity:
                if not disk.eligible:
                    raise InstallError(f"{disk.path} đang được sử dụng, đã dừng cài đặt")
                return
        raise InstallError(f"{self.identity[0]} đã thay đổi hoặc bị rút ra, đã dừng cài đặt")


@dataclass(frozen=True)
class WriteFile:
    """Write a text file in the target system.

    ``mode=None`` leaves permissions alone, which is required on the FAT boot
    partition where changing them fails.
    """

    path: str
    content: str
    mode: int | None = 0o644
    optional: bool = False

    def describe(self) -> str:
        return f"Ghi tệp /{self.path}"

    def execute(self, ctx: Context, on_line: LineSink) -> None:
        destination = inside(ctx.target, self.path)
        _replace_file(destination)
        if self.mode is None:
            destination.write_text(self.content, encoding="utf-8")
            return
        # Create with tight permissions first so secrets are never readable.
        descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(self.content)
        destination.chmod(self.mode)


def filter_fstab(text: str) -> str:
    """Drop swap entries that ``genfstab`` copied from the running system."""
    kept: list[str] = []
    for block in re.split(r"\n\s*\n", text.strip("\n")):
        entries = [line.split() for line in block.splitlines() if not line.startswith("#")]
        if any(len(entry) >= 3 and entry[2] == "swap" for entry in entries):
            continue
        kept.append(block)
    return "\n\n".join(kept) + "\n"


@dataclass(frozen=True)
class AppendFstab:
    optional: bool = False

    def describe(self) -> str:
        return "Tạo bảng gắn ổ đĩa (/etc/fstab)"

    def execute(self, ctx: Context, on_line: LineSink) -> None:
        generated = filter_fstab(ctx.runner.run(("genfstab", "-U", str(ctx.target))).stdout)
        mounts = [
            line.split()[1]
            for line in generated.splitlines()
            if line and not line.startswith("#") and len(line.split()) >= 3
        ]
        if "/" not in mounts or "/boot" not in mounts:
            raise InstallError("fstab thiếu phân vùng / hoặc /boot")
        destination = inside(ctx.target, "etc/fstab")
        _replace_file(destination)
        with destination.open("a", encoding="utf-8") as handle:
            handle.write("\n" + generated)


def _copy(source: Path, destination: Path, mode: int) -> None:
    if not source.is_file():
        raise InstallError(f"Thiếu tệp hệ thống SenOS: {source}")
    _replace_file(destination)
    if destination.exists():
        destination.unlink()
    shutil.copyfile(source, destination)
    destination.chmod(mode)


@dataclass(frozen=True)
class CopySystemFiles:
    """Copy the SenOS desktop and tools listed in the image manifest."""

    optional: bool = False

    def describe(self) -> str:
        return "Chép giao diện và công cụ SenOS"

    def execute(self, ctx: Context, on_line: LineSink) -> None:
        try:
            manifest = json.loads((ctx.source / MANIFEST_PATH).read_text(encoding="utf-8"))
            overlay = ctx.source / INSTALLED_OVERLAY
            # Read every entry first, so a damaged manifest copies nothing at all.
            files = [
                (base, str(entry["path"]), int(entry["mode"], 8))
                for base, key in ((ctx.source, "system"), (overlay, "installed"))
                for entry in manifest[key]
            ]
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise InstallError("Không đọc được danh sách tệp SenOS (manifest)") from exc
        for base, relative, mode in files:
            _copy(inside(base, relative), inside(ctx.target, relative), mode)
        on_line(f"Đã chép {len(files)} tệp")


def enable_locales(text: str, locales: Iterable[str]) -> str:
    """Uncomment the requested UTF-8 locales in the contents of ``locale.gen``."""
    lines = text.splitlines()
    for locale in dict.fromkeys(locales):
        wanted = f"{locale} UTF-8"
        for index, line in enumerate(lines):
            if line.lstrip("#").strip() == wanted:
                lines[index] = wanted
                break
        else:
            lines.append(wanted)
    return "\n".join(lines) + "\n"


@dataclass(frozen=True)
class EnableLocales:
    locales: tuple[str, ...]
    optional: bool = False

    def describe(self) -> str:
        return "Bật ngôn ngữ: " + ", ".join(dict.fromkeys(self.locales))

    def execute(self, ctx: Context, on_line: LineSink) -> None:
        destination = inside(ctx.target, "etc/locale.gen")
        current = destination.read_text(encoding="utf-8") if destination.exists() else ""
        _replace_file(destination)
        destination.write_text(enable_locales(current, self.locales), encoding="utf-8")


def boot_entry(uuid: str, filesystem: str) -> str:
    options = [f"root=UUID={uuid}", "rw"]
    if filesystem == "btrfs":
        options.append("rootflags=subvol=@")
    # zswap off: SenOS compresses memory with zram, and both at once wastes work.
    options += ["quiet", "loglevel=3", "zswap.enabled=0", "nowatchdog"]
    return (
        "title   SenOS\n"
        "linux   /vmlinuz-linux-zen\n"
        "initrd  /initramfs-linux-zen.img\n"
        f"options {' '.join(options)}\n"
    )


@dataclass(frozen=True)
class VerifyBootLoader:
    """``bootctl --graceful`` can succeed without installing anything."""

    optional: bool = False

    def describe(self) -> str:
        return "Kiểm tra trình khởi động trên phân vùng EFI"

    def execute(self, ctx: Context, on_line: LineSink) -> None:
        for required in ("boot/EFI/systemd/systemd-bootx64.efi", "boot/EFI/BOOT/BOOTX64.EFI"):
            if not (ctx.target / required).is_file():
                raise InstallError(f"Thiếu /{required}, hệ thống sẽ không khởi động được")


@dataclass(frozen=True)
class WriteBootEntry:
    root_partition: str
    filesystem: str
    optional: bool = False

    def describe(self) -> str:
        return "Tạo mục khởi động SenOS"

    def execute(self, ctx: Context, on_line: LineSink) -> None:
        for required in ("boot/vmlinuz-linux-zen", "boot/initramfs-linux-zen.img"):
            if not (ctx.target / required).is_file():
                raise InstallError(f"Thiếu /{required}, hệ thống sẽ không khởi động được")
        uuid = ctx.runner.run(
            ("blkid", "-s", "UUID", "-o", "value", self.root_partition)
        ).stdout.strip()
        if not _UUID.fullmatch(uuid):
            raise InstallError("Không đọc được UUID của phân vùng hệ thống")
        WriteFile(
            "boot/loader/entries/senos.conf", boot_entry(uuid, self.filesystem), mode=None
        ).execute(ctx, on_line)


@dataclass(frozen=True)
class CopyNetworkProfiles:
    """Keep the Wi-Fi networks that were set up in the live session."""

    optional: bool = True

    def describe(self) -> str:
        return "Giữ lại các mạng Wi-Fi đã kết nối"

    def execute(self, ctx: Context, on_line: LineSink) -> None:
        relative = "etc/NetworkManager/system-connections"
        source = ctx.source / relative
        if not source.is_dir():
            return
        for profile in sorted(source.glob("*.nmconnection")):
            _copy(profile, inside(ctx.target, f"{relative}/{profile.name}"), 0o600)


@dataclass(frozen=True)
class CopyInstallLog:
    log_path: str
    optional: bool = True

    def describe(self) -> str:
        return "Lưu nhật ký cài đặt vào hệ thống mới"

    def execute(self, ctx: Context, on_line: LineSink) -> None:
        source = Path(self.log_path)
        if source.is_file():
            _copy(source, inside(ctx.target, "var/log/senos-install.log"), 0o600)
