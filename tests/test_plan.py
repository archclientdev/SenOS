from __future__ import annotations

from pathlib import Path

import pytest

from fakes import lsblk, node
from senos.installer.actions import Command, VerifyDisk, WriteFile
from senos.installer.config import InstallConfig
from senos.installer.disks import parse_lsblk
from senos.installer.plan import (
    PlanOptions,
    build_plan,
    layout_preview,
    parse_package_list,
    partition_script,
    read_packages,
)

ROOT = Path(__file__).resolve().parents[1]
DISK = parse_lsblk(lsblk(node("nvme0n1")))[0]
OPTIONS = PlanOptions(packages=("base", "linux-zen"))
DESTRUCTIVE = ("wipefs", "sfdisk", "mkfs.fat", "mkfs.ext4", "mkfs.btrfs")


def config(**changes: object) -> InstallConfig:
    data = {"disk": DISK.path, "username": "sen", "password": "mat-khau-bi-mat", **changes}
    return InstallConfig.from_dict(data)


def commands(steps) -> list[tuple[str, ...]]:
    return [a.argv for step in steps for a in step.actions if isinstance(a, Command)]


def test_step_order() -> None:
    ids = [step.id for step in build_plan(config(), DISK, OPTIONS)]
    assert ids == [
        "prepare", "partition", "format", "mount", "base",
        "files", "configure", "user", "services", "boot", "finish",
    ]  # fmt: skip


def test_disk_is_verified_immediately_before_the_first_write() -> None:
    steps = build_plan(config(), DISK, OPTIONS)
    actions = [action for step in steps for action in step.actions]
    first = next(
        i for i, a in enumerate(actions) if isinstance(a, Command) and a.argv[0] in DESTRUCTIVE
    )
    assert isinstance(actions[first - 1], VerifyDisk)
    assert actions[first - 1].identity == DISK.identity


@pytest.mark.parametrize("filesystem", ["ext4", "btrfs"])
def test_destructive_commands_only_touch_the_chosen_disk(filesystem: str) -> None:
    steps = build_plan(config(filesystem=filesystem), DISK, OPTIONS)
    destructive = [argv for argv in commands(steps) if argv[0] in DESTRUCTIVE]
    assert {argv[0] for argv in destructive} >= {"wipefs", "sfdisk", "mkfs.fat"}
    for argv in destructive:
        assert argv[-1] in (DISK.path, f"{DISK.path}p1", f"{DISK.path}p2")


def test_configuration_for_another_disk_is_refused() -> None:
    with pytest.raises(ValueError):
        build_plan(config(disk="/dev/sda"), DISK, OPTIONS)


def test_password_only_travels_on_standard_input() -> None:
    steps = build_plan(config(), DISK, OPTIONS)
    for step in steps:
        for action in step.actions:
            assert "mat-khau-bi-mat" not in action.describe()
            assert "mat-khau-bi-mat" not in repr(action)
    secret = [a for s in steps for a in s.actions if isinstance(a, Command) and a.secret]
    assert [a.input_text for a in secret] == ["sen:mat-khau-bi-mat\n"]


def test_btrfs_uses_subvolumes_and_ext4_does_not() -> None:
    btrfs = commands(build_plan(config(filesystem="btrfs"), DISK, OPTIONS))
    assert sum(argv[:3] == ("btrfs", "subvolume", "create") for argv in btrfs) == 4
    assert any("subvol=@home,compress=zstd:1,noatime" in argv for argv in btrfs)
    ext4 = commands(build_plan(config(), DISK, OPTIONS))
    assert not any(argv[0] == "btrfs" for argv in ext4)


def test_nvidia_choice_writes_the_module_option() -> None:
    def written(nvidia: bool) -> set[str]:
        steps = build_plan(config(nvidia=nvidia), DISK, OPTIONS)
        return {a.path for s in steps for a in s.actions if isinstance(a, WriteFile)}

    assert "etc/modprobe.d/senos-nvidia.conf" in written(True)
    assert "etc/modprobe.d/senos-nvidia.conf" not in written(False)


def test_live_only_commands_are_skipped_outside_the_usb() -> None:
    argv = commands(build_plan(config(), DISK, PlanOptions(packages=("base",), live=False)))
    assert not any(command[0] in ("pacman", "reflector", "timedatectl") for command in argv)


def test_root_account_is_locked_and_services_enabled() -> None:
    argv = commands(build_plan(config(), DISK, OPTIONS))
    assert ("arch-chroot", "/mnt/senos", "passwd", "--lock", "root") in argv
    enable = next(c for c in argv if "enable" in c)
    assert {"NetworkManager.service", "greetd.service", "bluetooth.service"} <= set(enable)


def test_partition_layout() -> None:
    script = partition_script()
    assert script.startswith("label: gpt\n") and script.count("type=") == 2
    esp, root = layout_preview(DISK, "ext4")
    assert esp["size"] + root["size"] == DISK.size


def test_package_list_parsing() -> None:
    assert parse_package_list("# c\nbase  # why\n\n  vim\n") == ["base", "vim"]


@pytest.mark.parametrize("android", [True, False])
@pytest.mark.parametrize("nvidia", [True, False])
def test_package_selection(android: bool, nvidia: bool) -> None:
    packages = read_packages(ROOT / "packages", android=android, nvidia=nvidia)
    assert len(packages) == len(set(packages))
    assert {"base", "linux-zen", "linux-firmware", "hyprland", "networkmanager"} <= set(packages)
    assert ("waydroid" in packages) is android
    assert ("nvidia-open-dkms" in packages) is nvidia
