"""``senos-mode``: switch between SenOS modes."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

from senos import __version__
from senos.common.lock import single_instance
from senos.common.runner import CommandError, Runner
from senos.mode import policy
from senos.mode.desktop import Desktop, state_directory

MONITOR = ("udevadm", "monitor", "--udev", "--subsystem-match=power_supply")


def label(choice: str) -> str:
    return "Tự động" if choice == policy.AUTO else policy.PROFILES[choice].label


def describe(desktop: Desktop) -> str:
    current = label(desktop.wanted())
    return f"Tự động, đang dùng {current}" if desktop.choice == policy.AUTO else current


def waybar_status(desktop: Desktop) -> str:
    profile = desktop.wanted()
    tooltip = f"Chế độ: {describe(desktop)}\nBấm để chọn, chuột phải để bật tắt Chơi game"
    return json.dumps(
        {"text": policy.PROFILES[profile].icon, "tooltip": tooltip, "class": profile},
        ensure_ascii=False,
    )


def menu(desktop: Desktop) -> None:
    rows: dict[str, str] = {}
    for choice in policy.CHOICES:
        mark = "●" if choice == desktop.choice else "○"
        auto = choice == policy.AUTO
        summary = "theo máy và pin" if auto else policy.PROFILES[choice].summary
        rows[f"{mark} {label(choice)}: {summary}"] = choice
    picked = desktop.runner.run(
        ("senos-launcher", "--dmenu", "--prompt", "Chế độ  ",
         "--lines", str(len(rows)), "--width", "60"),
        input_text="\n".join(rows) + "\n",
        check=False,
    )  # fmt: skip
    chosen = rows.get(picked.stdout.rstrip("\n"))
    if picked.ok and chosen:
        desktop.announce(desktop.select(chosen))


def power_events() -> Iterator[str]:
    """Lines from udev about chargers and batteries. No polling."""
    with subprocess.Popen(MONITOR, stdout=subprocess.PIPE, text=True) as process:
        try:
            assert process.stdout is not None
            yield from process.stdout
        finally:
            process.terminate()


def watch(desktop: Desktop, runtime: Path, instance: str) -> None:
    """Run one watcher per Hyprland instance."""
    with single_instance(runtime / f"senos-mode-{instance}.lock") as first:
        if first:
            desktop.watch(power_events())


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="senos-mode", description="Chế độ của SenOS")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("status", help="xem chế độ đang dùng")
    choose = commands.add_parser("set", help="đặt chế độ")
    choose.add_argument(
        "choice",
        choices=policy.CHOICES,
        help="auto: tự động, beauty: đẹp, light: nhẹ, saver: tiết kiệm pin, game: chơi game",
    )
    commands.add_parser("toggle-game", help="bật hoặc tắt chế độ Chơi game")
    commands.add_parser("menu", help="chọn chế độ bằng danh sách")
    commands.add_parser("waybar", help="dữ liệu cho thanh trạng thái")
    commands.add_parser("watch", help="tự đổi theo nguồn điện (desktop tự chạy)")
    return parser


def run(args: argparse.Namespace, desktop: Desktop) -> int:
    if args.command in (None, "status"):
        print(f"Chế độ: {describe(desktop)}")
    elif args.command == "set":
        desktop.announce(desktop.select(args.choice))
        print(f"Chế độ: {describe(desktop)}")
    elif args.command == "toggle-game":
        desktop.announce(desktop.select(policy.AUTO if desktop.choice == "game" else "game"))
    elif args.command == "menu":
        menu(desktop)
    elif args.command == "waybar":
        print(waybar_status(desktop))
    else:
        runtime = Path(os.environ.get("XDG_RUNTIME_DIR") or "")
        instance = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", "")
        if not runtime.is_absolute() or not instance:
            print("Lệnh watch chỉ chạy bên trong desktop SenOS.", file=sys.stderr)
            return 1
        watch(desktop, runtime, instance)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return run(args, Desktop(Runner(), state_directory()))
    except KeyboardInterrupt:
        return 130
    except (CommandError, OSError) as exc:
        print(f"Lỗi: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
