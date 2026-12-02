"""Read-only hardware detection from ``/sys`` and ``/proc``.

Every function accepts a ``root`` directory so that tests can point it at a
fake file tree.
"""

from __future__ import annotations

from pathlib import Path

GPU_VENDORS = {
    "0x8086": "intel",
    "0x1002": "amd",
    "0x10de": "nvidia",
    "0x1af4": "virtio",
    "0x15ad": "vmware",
    "0x80ee": "virtualbox",
    "0x1234": "qemu",
}


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def gpu_vendors(root: Path = Path("/")) -> list[str]:
    """Return the vendors of all display controllers, without duplicates."""
    found: list[str] = []
    devices = root / "sys/bus/pci/devices"
    if not devices.is_dir():
        return found
    for device in sorted(devices.iterdir()):
        if not _read(device / "class").startswith("0x03"):
            continue
        vendor = GPU_VENDORS.get(_read(device / "vendor").lower(), "other")
        if vendor not in found:
            found.append(vendor)
    return found


def cpu_vendor(root: Path = Path("/")) -> str:
    """Return ``intel``, ``amd`` or ``other``."""
    info = _read(root / "proc/cpuinfo")
    if "GenuineIntel" in info:
        return "intel"
    if "AuthenticAMD" in info:
        return "amd"
    return "other"


def memory_bytes(root: Path = Path("/")) -> int:
    """Return total RAM in bytes, or 0 when unknown."""
    for line in _read(root / "proc/meminfo").splitlines():
        if line.startswith("MemTotal:"):
            fields = line.split()
            if len(fields) >= 2 and fields[1].isdigit():
                return int(fields[1]) * 1024
    return 0


def is_uefi(root: Path = Path("/")) -> bool:
    return (root / "sys/firmware/efi").is_dir()


def battery_percent(root: Path = Path("/")) -> tuple[int, bool] | None:
    """Return ``(percent, is_discharging)`` for the first battery, if any."""
    supplies = root / "sys/class/power_supply"
    if not supplies.is_dir():
        return None
    for supply in sorted(supplies.iterdir()):
        if _read(supply / "type") != "Battery" or _read(supply / "scope") == "Device":
            continue
        capacity = _read(supply / "capacity")
        if capacity.isdigit():
            return int(capacity), _read(supply / "status") == "Discharging"
    return None
