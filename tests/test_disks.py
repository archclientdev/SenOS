from __future__ import annotations

import pytest

from fakes import FakeRunner, lsblk, node
from senos.installer.disks import (
    BLOCKER_MESSAGES,
    GIB,
    demo_disks,
    list_disks,
    parse_lsblk,
    partition_path,
)


def only(*nodes: dict):
    (disk,) = parse_lsblk(lsblk(*nodes))
    return disk


def part(name: str, **extra: object) -> dict:
    return node(name, 100 * GIB, "part", **extra)


def test_empty_disk_is_eligible() -> None:
    disk = only(node("nvme0n1"))
    assert disk.eligible and disk.identity == ("/dev/nvme0n1", 500 * GIB, "SERIAL-nvme0n1")


def test_unused_partitions_do_not_block() -> None:
    disk = only(node("sda", children=[part("sda1", fstype="ntfs")]))
    assert disk.eligible and disk.partitions[0].fstype == "ntfs"


@pytest.mark.parametrize(
    ("device", "blocker"),
    [
        (node("sda", 31 * GIB), "too_small"),
        (node("sda", ro=True), "readonly"),
        (node("sda", ro="1"), "readonly"),
        (node("sda", children=[part("sda1", mountpoints=["/mnt/data"])]), "mounted"),
        (node("sda", children=[part("sda1", mountpoints=["[SWAP]"])]), "mounted"),
        (node("sda", mountpoints=["/srv"]), "mounted"),
        (node("sdb", children=[part("sdb1", fstype="iso9660")]), "boot_media"),
        (node("sdb", fstype="iso9660"), "boot_media"),
        (
            node("sdb", children=[part("sdb1", mountpoints=["/run/archiso/bootmnt"])]),
            "boot_media",
        ),
        (
            node("sda", children=[part("sda1", children=[node("root", kind="crypt")])]),
            "holders",
        ),
        (node("sda", children=[node("md0", kind="raid1")]), "holders"),
    ],
)
def test_unsafe_disks_are_blocked(device: dict, blocker: str) -> None:
    disk = only(device)
    assert blocker in disk.blockers
    assert not disk.eligible
    assert BLOCKER_MESSAGES[blocker] in disk.to_dict()["blockers"]


def test_mount_deep_inside_a_container_blocks() -> None:
    volume = node("vg-root", kind="lvm", mountpoints=["/"])
    disk = only(node("sda", children=[part("sda1", children=[volume])]))
    assert {"mounted", "holders"} <= set(disk.blockers)


def test_old_lsblk_mountpoint_field() -> None:
    child = part("sda1", mountpoint="/home")
    del child["mountpoints"]
    assert "mounted" in only(node("sda", children=[child])).blockers


@pytest.mark.parametrize(
    "device",
    [
        node("loop0"),
        node("zram0"),
        node("sr0", kind="rom"),
        node("dm-0"),
        node("mmcblk0boot0"),
        node("mmcblk0rpmb"),
        node("sda", 0),
        node("sda1", kind="part"),
    ],
)
def test_virtual_and_special_devices_are_ignored(device: dict) -> None:
    assert parse_lsblk(lsblk(device)) == []


def test_emmc_main_device_is_listed() -> None:
    assert only(node("mmcblk0")).eligible


def test_eligible_disks_come_first() -> None:
    disks = parse_lsblk(lsblk(node("sda", 8 * GIB), node("sdb")))
    assert [disk.name for disk in disks] == ["sdb", "sda"]


@pytest.mark.parametrize("output", ["", "not json", "{}", "[]"])
def test_unreadable_output_is_an_error(output: str) -> None:
    with pytest.raises(ValueError, match="lsblk"):
        parse_lsblk(output)


@pytest.mark.parametrize(
    ("disk", "expected"),
    [
        ("/dev/sda", "/dev/sda2"),
        ("/dev/vda", "/dev/vda2"),
        ("/dev/nvme0n1", "/dev/nvme0n1p2"),
        ("/dev/mmcblk0", "/dev/mmcblk0p2"),
    ],
)
def test_partition_path(disk: str, expected: str) -> None:
    assert partition_path(disk, 2) == expected


def test_list_disks_asks_lsblk_for_json() -> None:
    runner = FakeRunner({"lsblk": lsblk(node("sda"))})
    assert [disk.name for disk in list_disks(runner)] == ["sda"]
    assert "--json" in runner.calls[0] and "--bytes" in runner.calls[0]


def test_demo_disks_include_a_blocked_one() -> None:
    assert [disk.eligible for disk in demo_disks()] == [True, True, False]
