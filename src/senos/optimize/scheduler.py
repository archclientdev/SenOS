"""Choose a sched-ext CPU scheduler through ``scx_loader``."""

from __future__ import annotations

from pathlib import Path

from senos.common.runner import Runner
from senos.optimize.errors import OptimizeError
from senos.optimize.system import sched_ext_supported

CONFIG = "etc/scx_loader/config.toml"
SERVICE = "scx_loader.service"
# A short list of general-purpose choices; scx-scheds ships many more.
SCHEDULERS = {
    "bpfland": "ưu tiên cửa sổ đang dùng, hợp desktop",
    "lavd": "giảm độ trễ, hợp chơi game",
    "flash": "chia đều và ổn định khi tải nặng",
}


def _configuration(path: Path, name: str) -> str:
    """Set the default scheduler and keep every other setting in the file."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        lines = []
    kept = [
        line
        for line in lines
        if line.split("=")[0].strip() not in ("default_sched", "default_mode")
    ]
    # Top-level keys have to come before the first [table].
    ours = [f'default_sched = "scx_{name}"', 'default_mode = "Auto"']
    return "\n".join([*ours, *kept]) + "\n"


def enable(runner: Runner, name: str, root: Path = Path("/")) -> None:
    if name not in SCHEDULERS:
        raise OptimizeError("Chọn một trong: " + ", ".join(SCHEDULERS))
    if not sched_ext_supported(root):
        raise OptimizeError("Nhân đang chạy không hỗ trợ sched-ext (cần Linux 6.12 trở lên)")
    if not (root / "usr/bin/scx_loader").is_file():
        raise OptimizeError("Thiếu gói. Chạy: sudo pacman -S scx-scheds scx-tools")
    config = root / CONFIG
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(_configuration(config, name), encoding="utf-8")
    runner.run(("systemctl", "enable", SERVICE), timeout=60)
    runner.run(("systemctl", "restart", SERVICE), timeout=60)


def disable(runner: Runner) -> None:
    """Return to the kernel's own scheduler."""
    runner.run(("systemctl", "disable", "--now", SERVICE), timeout=60)
