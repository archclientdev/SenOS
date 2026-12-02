"""Keep Android ready in the background, without the user asking."""

from __future__ import annotations

import os
import sys
import time
from collections.abc import Callable, Mapping
from pathlib import Path

from senos.android import provision
from senos.android.waydroid import AndroidError, Waydroid
from senos.common.notify import notify
from senos.common.runner import CommandError

# Android keeps about 1.5 GB busy, so only machines with room start it for you.
PREWARM_MEMORY = 8 * 1024**3
WAIT_LIMIT = 2 * 3600
POLL = 30


def opt_out_file(environment: Mapping[str, str] = os.environ) -> Path:
    base = environment.get("XDG_CONFIG_HOME") or f"{environment.get('HOME', '')}/.config"
    return Path(base) / "senos/no-android-autostart"


def set_keep_ready(path: Path, enabled: bool) -> None:
    if enabled:
        path.unlink(missing_ok=True)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()


def preparation(android: Waydroid, state: Path) -> str:
    progress = provision.read(state)
    if progress is None:
        return provision.READY if android.initialized else provision.NONE
    return progress.state


def autostart(
    android: Waydroid,
    *,
    state: Path,
    memory: int,
    battery: tuple[int, bool] | None,
    opted_out: bool,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """Wait for the first-boot download, then warm Android up if the machine can afford it."""
    announced = False
    deadline = clock() + WAIT_LIMIT
    while (status := preparation(android, state)) != provision.READY:
        if status in (provision.NONE, provision.BLOCKED) or clock() >= deadline:
            return
        if not announced:
            announced = True
            notify(
                android.runner,
                "Đang chuẩn bị Android",
                "SenOS tải khoảng 1 GB ở nền. Bạn cứ dùng máy bình thường, xong sẽ có thông báo.",
                key="senos-android",
            )
        sleep(POLL)
    if announced:
        notify(
            android.runner,
            "Android đã sẵn sàng",
            "Mở bằng nút Android trên dock hoặc Super + A. CH Play: Super + G.",
            key="senos-android",
        )
    on_battery = battery is not None and battery[1]
    if opted_out or on_battery or memory < PREWARM_MEMORY:
        return
    try:
        android.ensure_running()
    except (AndroidError, CommandError) as exc:
        print(f"Android: {exc}", file=sys.stderr)
