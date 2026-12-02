"""Prepare Android in the background, so nobody has to type a setup command.

A systemd service downloads the image after the first boot, when the network is
up. Its progress is a one-line file that the desktop can read without privileges.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from senos.android.waydroid import AndroidError, Waydroid
from senos.common.runner import CommandError

STATE_FILE = Path("/var/lib/senos/android.state")
UNIT = "senos-android-provision.service"
# Must match RestartPreventExitStatus in the unit: retrying cannot fix these.
PERMANENT_EXIT = 2

PENDING = "pending"  # the installer wrote it; the service has not started yet
DOWNLOADING = "downloading"
RETRYING = "retrying"
BLOCKED = "blocked"
READY = "ready"
NONE = "none"  # no state file at all
STATES = (PENDING, DOWNLOADING, RETRYING, BLOCKED, READY)


@dataclass(frozen=True)
class Progress:
    state: str
    detail: str = ""


def read(path: Path = STATE_FILE) -> Progress | None:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    state, _, detail = text.strip().partition(" ")
    return Progress(state, detail.strip()) if state in STATES else None


def write(path: Path, state: str, detail: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = f"{state} {' '.join(detail.split())[:300]}".strip()
    # Replace in one step: the desktop may read the file at any moment.
    temporary = path.with_name(f".{path.name}.{os.getpid()}")
    temporary.write_text(line + "\n", encoding="utf-8")
    temporary.chmod(0o644)
    temporary.replace(path)


def explain(android: Waydroid, progress: Progress | None) -> str:
    """Tell the user why Android is not ready yet, and what happens next."""
    if not android.installed:
        return (
            "SenOS này được cài không kèm Android. Muốn dùng: "
            "sudo pacman -S waydroid android-tools rồi sudo senos-android setup"
        )
    if progress is None:
        return f"SenOS chưa bắt đầu chuẩn bị Android. Chạy: sudo systemctl start {UNIT}"
    if progress.state == PENDING:
        return "Android sẽ được tải ngay khi máy có mạng (khoảng 1 GB). Bạn không cần làm gì thêm."
    if progress.state == DOWNLOADING:
        return (
            "Android đang được tải ở nền (khoảng 1 GB). "
            "Xong sẽ có thông báo, bạn cứ dùng máy bình thường."
        )
    if progress.state == RETRYING:
        return (
            f"Chưa tải được Android ({progress.detail}). "
            "SenOS tự thử lại sau vài phút, hãy kiểm tra kết nối mạng."
        )
    if progress.state == BLOCKED:
        return f"Không chuẩn bị được Android: {progress.detail}"
    return "Android báo đã sẵn sàng nhưng thiếu cấu hình. Chạy: sudo senos-android setup --force"


def run(state: Path, action: Callable[[], None]) -> int:
    """Run the setup ``action`` and record how it went. Returns an exit status."""
    write(state, DOWNLOADING)
    try:
        action()
    except AndroidError as exc:
        write(state, BLOCKED, str(exc))
        print(f"Lỗi: {exc}", file=sys.stderr)
        return PERMANENT_EXIT
    except CommandError as exc:
        write(state, RETRYING, "không tải được hình ảnh, kiểm tra mạng")
        print(f"Lỗi: {exc}", file=sys.stderr)
        return 1
    write(state, READY)
    return 0
