"""Find disks and decide which of them are safe to erase.

The installer only ever offers a whole disk that nothing is currently using.
The decision is made here, in one place, and re-checked immediately before the
first destructive command.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from senos.common.runner import Runner

GIB = 1024**3
MIN_DISK_BYTES = 32 * GIB

LSBLK_COMMAND = (
    "lsblk",
    "--json",
    "--bytes",
    "--output",
    "NAME,PATH,SIZE,TYPE,MODEL,SERIAL,TRAN,RM,RO,MOUNTPOINTS,FSTYPE,LABEL",
)

# Kernel names that are never installation targets.
_IGNORED_PREFIXES = ("loop", "ram", "zram", "sr", "fd", "dm-", "md", "nbd")

BLOCKER_MESSAGES = {
    "readonly": "Ổ đĩa ở chế độ chỉ đọc",
    "too_small": "Dung lượng nhỏ hơn 32 GB",
    "boot_media": "Đây là USB hoặc đĩa cài đặt đang dùng",
    "mounted": "Đang được sử dụng, hãy gỡ phân vùng trước",
    "holders": "Đang thuộc LVM, RAID hoặc phân vùng mã hóa đang mở",
}


@dataclass(frozen=True)
class Partition:
    path: str
    size: int
    fstype: str = ""
    label: str = ""
    mountpoints: tuple[str, ...] = ()


@dataclass(frozen=True)
class Disk:
    name: str
    path: str
    size: int
    model: str = ""
    serial: str = ""
    transport: str = ""
    removable: bool = False
    readonly: bool = False
    partitions: tuple[Partition, ...] = ()
    blockers: tuple[str, ...] = ()

    @property
    def eligible(self) -> bool:
        return not self.blockers

    @property
    def identity(self) -> tuple[str, int, str]:
        """Values that must not change between selection and installation."""
        return (self.path, self.size, self.serial)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "path": self.path,
            "size": self.size,
            "model": self.model,
            "transport": self.transport,
            "removable": self.removable,
            "eligible": self.eligible,
            "blockers": [BLOCKER_MESSAGES[code] for code in self.blockers],
            "partitions": [
                {"path": p.path, "size": p.size, "fstype": p.fstype, "label": p.label}
                for p in self.partitions
            ],
        }


def partition_path(disk_path: str, number: int) -> str:
    """Return the device node of partition ``number`` on ``disk_path``."""
    separator = "p" if disk_path[-1:].isdigit() else ""
    return f"{disk_path}{separator}{number}"


def _flag(value: Any) -> bool:
    # util-linux prints booleans in new releases and "0"/"1" strings in old ones.
    return value in (True, 1, "1")


def _text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def _mountpoints(node: dict[str, Any]) -> tuple[str, ...]:
    values = node.get("mountpoints")
    if values is None:
        values = [node.get("mountpoint")]
    return tuple(str(item) for item in values if item)


def _descendants(node: dict[str, Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for child in node.get("children") or []:
        result.append(child)
        result.extend(_descendants(child))
    return result


def _blockers(node: dict[str, Any], size: int) -> tuple[str, ...]:
    tree = [node, *_descendants(node)]
    found: list[str] = []
    if _flag(node.get("ro")):
        found.append("readonly")
    if size < MIN_DISK_BYTES:
        found.append("too_small")
    mounts = [mount for item in tree for mount in _mountpoints(item)]
    is_live_media = any(item.get("fstype") == "iso9660" for item in tree) or any(
        mount.startswith("/run/archiso") for mount in mounts
    )
    if is_live_media:
        found.append("boot_media")
    if mounts:
        found.append("mounted")
    if any(item.get("type") not in ("part", None) for item in tree[1:]):
        found.append("holders")
    return tuple(found)


def parse_lsblk(output: str) -> list[Disk]:
    """Turn ``lsblk --json`` output into disks, eligible ones first."""
    try:
        data = json.loads(output)
        nodes = data["blockdevices"]
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        raise ValueError("Không đọc được danh sách ổ đĩa từ lsblk") from exc

    disks: list[Disk] = []
    for node in nodes:
        name = _text(node.get("name"))
        size = int(node.get("size") or 0)
        if node.get("type") != "disk" or size <= 0 or name.startswith(_IGNORED_PREFIXES):
            continue
        # eMMC exposes tiny hardware boot areas as separate "disks".
        if name.startswith("mmcblk") and ("boot" in name or name.endswith("rpmb")):
            continue
        partitions = tuple(
            Partition(
                path=_text(child.get("path")),
                size=int(child.get("size") or 0),
                fstype=_text(child.get("fstype")),
                label=_text(child.get("label")),
                mountpoints=_mountpoints(child),
            )
            for child in node.get("children") or []
            if child.get("type") == "part"
        )
        disks.append(
            Disk(
                name=name,
                path=_text(node.get("path")) or f"/dev/{name}",
                size=size,
                model=_text(node.get("model")),
                serial=_text(node.get("serial")),
                transport=_text(node.get("tran")),
                removable=_flag(node.get("rm")),
                readonly=_flag(node.get("ro")),
                partitions=partitions,
                blockers=_blockers(node, size),
            )
        )
    return sorted(disks, key=lambda disk: (not disk.eligible, disk.path))


def list_disks(runner: Runner) -> list[Disk]:
    return parse_lsblk(runner.run(LSBLK_COMMAND).stdout)


def demo_disks() -> list[Disk]:
    """Made-up disks used by ``--demo``; nothing here refers to real hardware."""
    return [
        Disk(
            name="nvme0n1",
            path="/dev/nvme0n1",
            size=477 * GIB,
            model="Ổ NVMe mẫu 512 GB",
            serial="DEMO-NVME",
            transport="nvme",
            partitions=(
                Partition("/dev/nvme0n1p1", GIB // 4, "vfat", "SYSTEM"),
                Partition("/dev/nvme0n1p2", 300 * GIB, "ntfs", "Windows"),
                Partition("/dev/nvme0n1p3", 176 * GIB, "ntfs", "Dữ liệu"),
            ),
        ),
        Disk(
            name="sda",
            path="/dev/sda",
            size=931 * GIB,
            model="Ổ SATA mẫu 1 TB",
            serial="DEMO-SATA",
            transport="sata",
            partitions=(Partition("/dev/sda1", 931 * GIB, "ext4", "data"),),
        ),
        Disk(
            name="sdb",
            path="/dev/sdb",
            size=15 * GIB,
            model="USB cài đặt SenOS",
            serial="DEMO-USB",
            transport="usb",
            removable=True,
            blockers=("too_small", "boot_media", "mounted"),
        ),
    ]
