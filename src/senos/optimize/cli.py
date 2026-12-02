"""``senos-optimize``: inspect and change performance settings."""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Callable
from pathlib import Path

from senos import __version__
from senos.common.runner import CommandError, Runner
from senos.optimize import scheduler, system
from senos.optimize.cachyos import SCRIPT_URL, CachyOS
from senos.optimize.errors import OptimizeError

ENABLE_PHRASE = "THEM CACHYOS"
DISABLE_PHRASE = "GO CACHYOS"

Ask = Callable[[str], str]


def _require_root() -> None:
    if os.geteuid() != 0:
        raise OptimizeError("Lệnh này cần quyền quản trị. Thêm sudo ở đầu lệnh.")


def _confirm(ask: Ask, phrase: str) -> bool:
    if ask(f"Gõ chính xác {phrase} để tiếp tục: ") == phrase:
        return True
    print("Câu xác nhận không khớp. Chưa có gì bị thay đổi.")
    return False


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="senos-optimize", description="Tối ưu SenOS")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status", help="xem nhân, mức CPU, bộ lập lịch, zram")
    choose = commands.add_parser("scheduler", help="đổi bộ lập lịch CPU (sched-ext)")
    choose.add_argument("name", choices=(*scheduler.SCHEDULERS, "off", "list"))
    cachy = commands.add_parser("cachyos", help="thêm hoặc gỡ kho và nhân CachyOS")
    cachy.add_argument("action", choices=("enable", "disable"))
    cachy.add_argument(
        "--no-kernel", action="store_true", help="chỉ thêm kho gói, giữ nhân linux-zen"
    )
    return parser


def run(
    args: argparse.Namespace,
    *,
    runner: Runner,
    cachyos: CachyOS,
    root: Path = Path("/"),
    ask: Ask = input,
) -> int:
    if args.command == "status":
        for key, value in system.status(runner, root):
            print(f"{key:<14}{value}")
    elif args.command == "scheduler":
        if args.name == "list":
            for name, text in scheduler.SCHEDULERS.items():
                print(f"  {name:<10}{text}")
            return 0
        _require_root()
        if args.name == "off":
            scheduler.disable(runner)
            print("Đã trở lại bộ lập lịch của nhân.")
        else:
            scheduler.enable(runner, args.name, root)
            print(f"Đã bật scx_{args.name}. Kiểm tra: senos-optimize status")
    elif args.action == "enable":
        _require_root()
        print(
            "SenOS sẽ chạy script chính thức của CachyOS bằng quyền root:\n"
            f"  {SCRIPT_URL}\n"
            "Script thêm khóa ký và kho của bên thứ ba, rồi cập nhật cả hệ thống.\n"
            "Hãy sao lưu dữ liệu quan trọng trước. Gỡ: sudo senos-optimize cachyos disable"
        )
        if not _confirm(ask, ENABLE_PHRASE):
            return 1
        cachyos.enable(kernel=not args.no_kernel)
        print("Xong. Hãy khởi động lại máy.")
    else:
        _require_root()
        print("Máy sẽ trở về nhân linux-zen và cài lại các gói từ kho Arch (tải khá nhiều).")
        if not _confirm(ask, DISABLE_PHRASE):
            return 1
        cachyos.disable()
        print("Xong. Hãy khởi động lại máy.")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    runner = Runner()
    try:
        return run(args, runner=runner, cachyos=CachyOS(runner))
    except (KeyboardInterrupt, EOFError):
        print("\nĐã hủy.")
        return 130
    except (OptimizeError, CommandError, OSError) as exc:
        print(f"Lỗi: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
