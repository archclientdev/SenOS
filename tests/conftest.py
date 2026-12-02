"""Shared fixtures."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from fakes import FakeRunner, lsblk, node, write
from senos.common.runner import Result
from senos.installer.disks import GIB

ROOT = Path(__file__).resolve().parents[1]
GENFSTAB = (
    "# /dev/nvme0n1p2\nUUID=1111-aaaa / ext4 rw,relatime 0 1\n\n"
    "# /dev/nvme0n1p1\nUUID=2222-BBBB /boot vfat rw 0 2\n\n"
    "# /dev/zram0\n/dev/zram0 none swap defaults 0 0\n"
)


@pytest.fixture
def disks_json() -> str:
    return lsblk(node("nvme0n1"), node("sdb", 16 * GIB, rm=True, tran="usb"))


@pytest.fixture
def live_source(tmp_path: Path) -> Path:
    """A miniature live system holding what the installer copies."""
    source = tmp_path / "live"
    write(source / "usr/bin/senos-tool", "#!/bin/sh\n")
    write(source / "etc/xdg/example.conf", "a=1\n")
    write(source / "usr/share/senos/installed/etc/greetd/config.toml", "[terminal]\nvt = 1\n")
    manifest = {
        "system": [
            {"path": "usr/bin/senos-tool", "mode": "755"},
            {"path": "etc/xdg/example.conf", "mode": "644"},
        ],
        "installed": [{"path": "etc/greetd/config.toml", "mode": "644"}],
    }
    write(source / "usr/share/senos/manifest.json", json.dumps(manifest))
    shutil.copytree(ROOT / "packages", source / "usr/share/senos/packages")
    write(source / "etc/NetworkManager/system-connections/nha.nmconnection", "[connection]\n")
    (source / "run/archiso").mkdir(parents=True)
    return source


@pytest.fixture
def target(tmp_path: Path) -> Path:
    path = tmp_path / "target"
    path.mkdir()
    return path


@pytest.fixture
def installer_runner(disks_json: str, target: Path) -> FakeRunner:
    """Pretends to be the tools of a live system during an installation."""

    def pacstrap(_argv: object, _input: object) -> Result:
        write(target / "boot/vmlinuz-linux-zen", "kernel")
        write(target / "boot/initramfs-linux-zen.img", "initramfs")
        write(target / "etc/locale.gen", "#en_US.UTF-8 UTF-8\n#vi_VN.UTF-8 UTF-8\n")
        return Result(0, "(1/2) installing base\n(2/2) installing hyprland")

    def chroot(argv: tuple[str, ...], _input: object) -> Result:
        if argv[2] == "bootctl":
            write(target / "boot/EFI/systemd/systemd-bootx64.efi", "efi")
            write(target / "boot/EFI/BOOT/BOOTX64.EFI", "efi")
        return Result(0)

    return FakeRunner(
        {
            "arch-chroot": chroot,
            "lsblk": disks_json,
            "pacstrap": pacstrap,
            "genfstab": GENFSTAB,
            "blkid": "1111-aaaa\n",
        }
    )
