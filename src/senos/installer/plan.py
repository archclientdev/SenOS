"""Translate a validated configuration into an ordered list of actions.

Building a plan has no side effects, so it can be shown to the user, compared
in tests and dry-run on any machine.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from senos.installer.actions import (
    Action,
    AppendFstab,
    Command,
    CopyInstallLog,
    CopyNetworkProfiles,
    CopySystemFiles,
    EnableLocales,
    VerifyBootLoader,
    VerifyDisk,
    WriteBootEntry,
    WriteFile,
)
from senos.installer.config import KEYBOARDS, InstallConfig
from senos.installer.disks import GIB, Disk, partition_path

ESP_SIZE_GIB = 1
# GPT partition type GUIDs from the Discoverable Partitions Specification.
ESP_TYPE = "C12A7328-F81F-11D2-BA4B-00A0C93EC93B"
ROOT_TYPE = "4F68BCE3-E8CD-4DB1-96E7-FBCAF984B709"

BTRFS_SUBVOLUMES = (
    ("@", ""),
    ("@home", "home"),
    ("@log", "var/log"),
    ("@pkg", "var/cache/pacman/pkg"),
)
BTRFS_OPTIONS = "compress=zstd:1,noatime"

ANDROID_SERVICE = "senos-android-provision.service"
ANDROID_STATE = "var/lib/senos/android.state"
SERVICES = (
    "NetworkManager.service",
    "bluetooth.service",
    "greetd.service",
    "fstrim.timer",
    "systemd-timesyncd.service",
    "power-profiles-daemon.service",
)


@dataclass(frozen=True)
class Step:
    id: str
    title: str
    weight: int
    actions: tuple[Action, ...]


@dataclass(frozen=True)
class PlanOptions:
    packages: tuple[str, ...]
    target: str = "/mnt/senos"
    live: bool = True
    log_path: str = "/var/log/senos-install.log"


def parse_package_list(text: str) -> list[str]:
    names = (line.split("#", 1)[0].strip() for line in text.splitlines())
    return [name for name in names if name]


def read_packages(directory: Path, *, android: bool, nvidia: bool) -> tuple[str, ...]:
    """Collect the packages for an installed system from the ``*.list`` files."""
    wanted = ["base", "desktop", "hardware", "apps"]
    if android:
        wanted.append("android")
    if nvidia:
        wanted.append("nvidia")
    packages: dict[str, None] = {}
    for group in wanted:
        text = (directory / f"{group}.list").read_text(encoding="utf-8")
        packages.update(dict.fromkeys(parse_package_list(text)))
    return tuple(packages)


def partition_script() -> str:
    """Input for ``sfdisk``: one EFI system partition and one root partition."""
    return (
        "label: gpt\n"
        f'size={ESP_SIZE_GIB}GiB, type={ESP_TYPE}, name="SENOS_ESP"\n'
        f'type={ROOT_TYPE}, name="SENOS_ROOT"\n'
    )


def layout_preview(disk: Disk, filesystem: str) -> list[dict[str, object]]:
    esp = ESP_SIZE_GIB * GIB
    return [
        {
            "path": partition_path(disk.path, 1),
            "size": esp,
            "fstype": "fat32",
            "label": "Khởi động",
        },
        {
            "path": partition_path(disk.path, 2),
            "size": max(disk.size - esp, 0),
            "fstype": filesystem,
            "label": "SenOS",
        },
    ]


def _chroot(target: str, *argv: str, **options: object) -> Command:
    return Command(("arch-chroot", target, *argv), **options)  # type: ignore[arg-type]


def _mount_actions(target: str, esp: str, root: str, filesystem: str) -> Iterable[Action]:
    yield Command(("mkdir", "-p", target))
    if filesystem == "btrfs":
        yield Command(("mount", root, target))
        for name, _ in BTRFS_SUBVOLUMES:
            yield Command(("btrfs", "subvolume", "create", f"{target}/{name}"))
        yield Command(("umount", target))
        for name, mountpoint in BTRFS_SUBVOLUMES:
            destination = f"{target}/{mountpoint}" if mountpoint else target
            yield Command(
                ("mount", "--mkdir", "-o", f"subvol={name},{BTRFS_OPTIONS}", root, destination)
            )
    else:
        yield Command(("mount", root, target))
    yield Command(("mount", "--mkdir", "-o", "fmask=0077,dmask=0077", esp, f"{target}/boot"))


def build_plan(config: InstallConfig, disk: Disk, options: PlanOptions) -> list[Step]:
    if config.disk != disk.path:
        raise ValueError("Cấu hình và ổ đĩa không khớp")
    target = options.target
    esp = partition_path(disk.path, 1)
    root = partition_path(disk.path, 2)
    console_keymap = KEYBOARDS[config.keyboard][1]

    prepare: list[Action] = [Command(("umount", "-R", target), optional=True)]
    if options.live:
        # These change the live session only, never the machine being installed.
        prepare += [
            Command(("timedatectl", "set-ntp", "true"), optional=True, timeout=30),
            Command(("systemctl", "start", "pacman-init.service"), optional=True, timeout=300),
            Command(
                ("pacman", "-Sy", "--noconfirm", "--needed", "archlinux-keyring"),
                optional=True,
                timeout=600,
            ),
            Command(
                (
                    "reflector",
                    "--protocol",
                    "https",
                    "--latest",
                    "20",
                    "--sort",
                    "rate",
                    "--download-timeout",
                    "5",
                    "--save",
                    "/etc/pacman.d/mirrorlist",
                ),
                optional=True,
                timeout=240,
            ),
        ]

    format_root = (
        Command(("mkfs.btrfs", "--force", "--label", "SENOS", root))
        if config.filesystem == "btrfs"
        else Command(("mkfs.ext4", "-F", "-L", "SENOS", root))
    )

    configure: list[Action] = [
        WriteFile("etc/hostname", f"{config.hostname}\n"),
        WriteFile(
            "etc/hosts",
            "127.0.0.1 localhost\n"
            "::1       localhost\n"
            f"127.0.1.1 {config.hostname}.localdomain {config.hostname}\n",
        ),
        WriteFile("etc/locale.conf", f"LANG={config.locale}\n"),
        WriteFile("etc/senos/keyboard-layout", f"{config.keyboard}\n"),
        EnableLocales(("en_US.UTF-8", config.locale)),
        _chroot(target, "locale-gen"),
        _chroot(target, "ln", "-sfn", f"/usr/share/zoneinfo/{config.timezone}", "/etc/localtime"),
        _chroot(target, "hwclock", "--systohc", optional=True),
    ]
    if config.nvidia:
        configure.append(
            WriteFile("etc/modprobe.d/senos-nvidia.conf", "options nvidia_drm modeset=1 fbdev=1\n")
        )

    user_add = ["useradd", "--create-home", "--groups", "wheel", "--shell", "/usr/bin/bash"]
    if config.full_name:
        user_add += ["--comment", config.full_name]
    user_add.append(config.username)

    services = (*SERVICES, ANDROID_SERVICE) if config.android else SERVICES
    # The image is downloaded after the first boot; this tells the desktop to expect it.
    android_state = (WriteFile(ANDROID_STATE, "pending\n", mode=0o644),) if config.android else ()

    return [
        Step("prepare", "Chuẩn bị môi trường cài đặt", 5, tuple(prepare)),
        Step(
            "partition",
            f"Phân vùng {disk.path}",
            2,
            (
                VerifyDisk(disk.identity),
                Command(("wipefs", "--all", "--force", disk.path)),
                Command(
                    ("sfdisk", "--wipe", "always", "--wipe-partitions", "always", disk.path),
                    input_text=partition_script(),
                ),
                Command(("udevadm", "settle"), timeout=60),
            ),
        ),
        Step(
            "format",
            "Định dạng phân vùng",
            3,
            (Command(("mkfs.fat", "-F", "32", "-n", "SENOS_EFI", esp)), format_root),
        ),
        Step(
            "mount",
            "Gắn phân vùng",
            1,
            tuple(_mount_actions(target, esp, root, config.filesystem)),
        ),
        Step(
            "base",
            "Tải và cài đặt hệ thống",
            70,
            (
                # mkinitcpio runs during pacstrap and needs this file to exist.
                WriteFile("etc/vconsole.conf", f"KEYMAP={console_keymap}\n"),
                Command(("pacstrap", "-K", target, *options.packages)),
                AppendFstab(),
            ),
        ),
        Step(
            "files",
            "Cài giao diện SenOS",
            3,
            (CopySystemFiles(), _chroot(target, "/usr/lib/senos/system-apply")),
        ),
        Step("configure", "Cấu hình ngôn ngữ, giờ và tên máy", 5, tuple(configure)),
        Step(
            "user",
            f"Tạo tài khoản {config.username}",
            2,
            (
                _chroot(target, *user_add),
                _chroot(
                    target,
                    "chpasswd",
                    input_text=f"{config.username}:{config.password}\n",
                    secret=True,
                ),
                _chroot(target, "passwd", "--lock", "root"),
                WriteFile("etc/sudoers.d/10-wheel", "%wheel ALL=(ALL:ALL) ALL\n", mode=0o440),
            ),
        ),
        Step(
            "services",
            "Bật mạng, Bluetooth và màn hình đăng nhập",
            2,
            (
                _chroot(target, "systemctl", "enable", *services),
                CopyNetworkProfiles(),
                *android_state,
            ),
        ),
        Step(
            "boot",
            "Cài trình khởi động",
            5,
            (
                _chroot(target, "mkinitcpio", "-P"),
                # arch-chroot uses a PID namespace, where bootctl leaves the firmware
                # boot list alone unless told otherwise. --graceful keeps a machine
                # with read-only firmware variables installable: it still boots
                # through the fallback path that VerifyBootLoader checks.
                _chroot(target, "bootctl", "--variables=yes", "--graceful", "install"),
                VerifyBootLoader(),
                WriteFile(
                    "boot/loader/loader.conf",
                    "default senos.conf\ntimeout 3\nconsole-mode max\neditor no\n",
                    mode=None,
                ),
                WriteBootEntry(root, config.filesystem),
            ),
        ),
        Step(
            "finish",
            "Hoàn tất",
            2,
            (
                CopyInstallLog(options.log_path),
                Command(("sync",)),
                Command(("umount", "-R", target)),
            ),
        ),
    ]
