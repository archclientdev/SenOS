"""Decide which profile fits the machine and its power source."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from senos.common import hardware


@dataclass(frozen=True)
class Profile:
    label: str
    summary: str
    power: str  # power-profiles-daemon profile
    icon: str  # Nerd Font glyph shown in the bar


AUTO = "auto"
# The effects of each profile live in /usr/share/senos/hypr/performance.lua.
PROFILES = {
    "beauty": Profile("Đẹp", "kính mờ, đổ bóng và chuyển động đầy đủ", "balanced", "\uf005"),
    "light": Profile("Nhẹ", "bỏ kính mờ và đổ bóng, giữ chuyển động", "balanced", "\uf1d8"),
    "saver": Profile("Tiết kiệm pin", "tắt hiệu ứng, CPU tiết kiệm", "power-saver", "\uf06c"),
    "game": Profile(
        "Chơi game", "tắt hiệu ứng và khoảng hở, CPU chạy hết sức", "performance", "\uf11b"
    ),
}
CHOICES = (AUTO, *PROFILES)

# A "4 GB" machine reports a little less than 4 GiB.
LOW_MEMORY = 9 * 1024**3 // 2
LOW_BATTERY = 30


@dataclass(frozen=True)
class Machine:
    memory: int  # bytes, 0 when unknown
    virtual: bool
    battery: int | None  # percent, None without a system battery
    discharging: bool


def is_virtual(root: Path = Path("/")) -> bool:
    try:
        cpuinfo = (root / "proc/cpuinfo").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    for line in cpuinfo.splitlines():
        if line.startswith("flags"):
            return "hypervisor" in line.split()
    return False


def detect(root: Path = Path("/")) -> Machine:
    battery = hardware.battery_percent(root)
    return Machine(
        memory=hardware.memory_bytes(root),
        virtual=is_virtual(root),
        battery=battery[0] if battery else None,
        discharging=battery[1] if battery else False,
    )


def resolve(choice: str, machine: Machine) -> str:
    """Turn the user's choice into the profile to use right now."""
    if choice in PROFILES:
        return choice
    if machine.discharging:
        low = machine.battery is not None and machine.battery <= LOW_BATTERY
        return "saver" if low else "light"
    if machine.virtual or 0 < machine.memory < LOW_MEMORY:
        return "light"
    return "beauty"
