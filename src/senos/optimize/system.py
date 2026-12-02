"""Read the performance-related state of the running system."""

from __future__ import annotations

import re
from pathlib import Path

from senos.common.runner import CommandError, Runner

DYNAMIC_LOADER = "/lib/ld-linux-x86-64.so.2"
_LEVEL = re.compile(r"^\s*(x86-64-v[234]) \(supported, searched\)", re.M)


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def parse_isa_level(output: str) -> str:
    """Return the highest x86-64 level in the dynamic loader's help text."""
    return max(_LEVEL.findall(output), default="x86-64")


def isa_level(runner: Runner) -> str:
    try:
        result = runner.run((DYNAMIC_LOADER, "--help"), check=False, timeout=30)
    except CommandError:
        return "không rõ"
    return parse_isa_level(result.stdout) if result.ok else "không rõ"


def sched_ext_supported(root: Path) -> bool:
    return (root / "sys/kernel/sched_ext").is_dir()


def active_scheduler(root: Path) -> str:
    base = root / "sys/kernel/sched_ext"
    if _read(base / "state") != "enabled":
        return "mặc định của nhân"
    return _read(base / "root/ops") or "sched-ext"


def cachyos_enabled(root: Path) -> bool:
    return bool(re.search(r"^\[cachyos[a-z0-9-]*\]", _read(root / "etc/pacman.conf"), re.M))


def status(runner: Runner, root: Path = Path("/")) -> list[tuple[str, str]]:
    swaps = _read(root / "proc/swaps")
    zswap = _read(root / "sys/module/zswap/parameters/enabled")
    return [
        ("Nhân", _read(root / "proc/sys/kernel/osrelease") or "không rõ"),
        ("Mức CPU", isa_level(runner)),
        ("Bộ lập lịch", active_scheduler(root)),
        ("zram", "đang bật" if "/dev/zram" in swaps else "đang tắt"),
        ("zswap", {"Y": "đang bật", "N": "đang tắt"}.get(zswap, "không rõ")),
        ("Kho CachyOS", "đã thêm" if cachyos_enabled(root) else "chưa thêm"),
    ]
