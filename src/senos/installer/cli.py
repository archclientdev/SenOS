"""``senos-install``: the terminal installer and the back end of the graphical one."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import signal
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path

from senos import __version__
from senos.common.runner import CommandError
from senos.installer import preflight
from senos.installer.config import FILESYSTEMS, KEYBOARDS, LOCALES
from senos.installer.disks import GIB, Disk
from senos.installer.service import InstallerService
from senos.installer.web import create_app
from senos.webui import browser

Ask = Callable[[str], str]
MARKS = {"ok": "[  ĐẠT  ]", "warn": "[ CHÚ Ý ]", "fail": "[  LỖI  ]"}


def format_size(size: int) -> str:
    return f"{size / GIB:,.0f} GB"


def describe_disk(disk: Disk) -> str:
    model = disk.model or "Ổ đĩa không rõ tên"
    return f"{disk.path:<16} {format_size(disk.size):>10}  {model} {disk.transport}".rstrip()


def _choose(ask: Ask, title: str, choices: dict[str, str], default: str) -> str:
    keys = list(choices)
    print(f"\n{title}")
    for number, key in enumerate(keys, 1):
        marker = " (mặc định)" if key == default else ""
        print(f"  {number}. {choices[key]}{marker}")
    while True:
        answer = ask("Chọn số: ").strip()
        if not answer:
            return default
        if answer.isdigit() and 1 <= int(answer) <= len(keys):
            return keys[int(answer) - 1]
        print("Lựa chọn không hợp lệ.")


def _text(ask: Ask, title: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    return ask(f"{title}{suffix}: ").strip() or default


def _yes(ask: Ask, title: str, default: bool) -> bool:
    answer = ask(f"{title} [{'C/k' if default else 'c/K'}]: ").strip().lower()
    return default if not answer else answer in ("c", "co", "có", "y", "yes")


def _password(secret: Ask) -> str:
    while True:
        first = secret("Mật khẩu: ")
        if first == secret("Nhập lại mật khẩu: "):
            return first
        print("Hai mật khẩu không giống nhau.")


def interactive(service: InstallerService, ask: Ask = input, secret: Ask = getpass.getpass) -> int:
    print(f"\nTrình cài đặt SenOS {__version__}")
    if service.demo:
        print("Chế độ xem thử: không có gì trên máy bị thay đổi.")

    disks = service.disks()
    checks = service.checks(disks)
    print("\nKiểm tra máy")
    for check in checks:
        detail = f": {check.detail}" if check.detail else ""
        print(f"  {MARKS[check.status]} {check.title}{detail}")
    if preflight.blocking(checks):
        print("\nHãy sửa các mục báo lỗi rồi chạy lại.")
        return 2

    usable = [disk for disk in disks if disk.eligible]
    labels = {disk.path: describe_disk(disk) for disk in usable}
    print("\nToàn bộ dữ liệu trên ổ được chọn sẽ bị xóa.")
    path = _choose(ask, "Ổ đĩa cài đặt", labels, usable[0].path)

    options = service.options()
    data: dict[str, object] = {"disk": path}
    data["filesystem"] = _choose(ask, "Hệ thống tệp", FILESYSTEMS, "ext4")
    data["full_name"] = _text(ask, "\nTên hiển thị (có thể bỏ trống)")
    while True:
        data["username"] = _text(ask, "Tên đăng nhập")
        data["password"] = _password(secret)
        data["hostname"] = _text(ask, "Tên máy", "senos")
        data["timezone"] = _text(ask, "Múi giờ", "Asia/Ho_Chi_Minh")
        data["locale"] = _choose(ask, "Ngôn ngữ", LOCALES, "vi_VN.UTF-8")
        data["keyboard"] = _choose(
            ask, "Bàn phím", {key: value[0] for key, value in KEYBOARDS.items()}, "us"
        )
        data["nvidia"] = bool(options["nvidiaDetected"]) and _yes(
            ask, "Phát hiện card NVIDIA. Cài driver mở (GTX 16xx, RTX trở lên)?", False
        )
        data["android"] = _yes(ask, "Cài lớp Android (Waydroid)?", True)
        preview = service.preview(data)
        if not preview["errors"]:
            break
        print("\nCần sửa lại:")
        for message in preview["errors"].values():
            print(f"  - {message}")
        if "disk" in preview["errors"]:
            return 1

    print("\nBản tóm tắt")
    print(f"  Ổ đĩa      {describe_disk(next(d for d in usable if d.path == path))}")
    for partition in preview["disk"]["partitions"]:
        print(f"  Sẽ xóa     {partition['path']} {partition['fstype']} {partition['label']}")
    for partition in preview["layout"]:
        print(
            f"  Tạo mới    {partition['path']} {partition['fstype']} "
            f"{format_size(int(partition['size']))}"
        )
    print(f"  Tài khoản  {data['username']} trên máy {data['hostname']}")
    for warning in preview["warnings"]:
        print(f"  Lưu ý: {warning}")

    print(f"\nĐể bắt đầu, gõ chính xác: {preview['phrase']}")
    confirm = ask("> ")
    if confirm != preview["phrase"]:
        print("Câu xác nhận không khớp. Chưa có gì bị thay đổi.")
        return 1

    errors = service.start(data, confirm, background=False)
    if errors:
        for message in errors.values():
            print(message)
        return 1
    result = service.progress.snapshot()
    if result["phase"] != "done":
        print(f"\nCài đặt thất bại: {result['error']}")
        return 1
    print("\nSenOS đã sẵn sàng. Rút USB và gõ: sudo systemctl reboot")
    return 0


def list_disks_command(service: InstallerService) -> int:
    for disk in service.disks():
        info = disk.to_dict()
        state = "dùng được" if disk.eligible else "; ".join(info["blockers"])
        print(f"{describe_disk(disk)}  ->  {state}")
    return 0


def serve(service: InstallerService, args: argparse.Namespace) -> int:
    app = create_app(service, port=args.port)
    if args.open:
        threading.Thread(target=app.serve, kwargs={"exit_when_idle": False}, daemon=True).start()
        try:
            browser.show_window(app.url, app.token, "senos-installer")
        finally:
            service.wait()
            app.server.shutdown()
        return 0
    # The launcher reads exactly one line and opens the window itself.
    print(json.dumps({"url": app.url, "token": app.token}), flush=True)
    # Closing a terminal must not interrupt an installation half way.
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    app.serve(exit_when_idle=True)
    service.wait()
    return 0


def gui() -> int:
    """Run as the desktop user: start the root back end and show its window."""
    command = ["/usr/bin/senos-install", "serve"]
    if os.geteuid() != 0:
        can_sudo = subprocess.run(["sudo", "-n", "true"], capture_output=True, check=False)
        command = (["sudo", "-n"] if can_sudo.returncode == 0 else ["pkexec"]) + command
    backend = subprocess.Popen(command, stdout=subprocess.PIPE, text=True, start_new_session=True)
    assert backend.stdout is not None
    line = backend.stdout.readline()
    try:
        session = json.loads(line)
        url, token = session["url"], session["token"]
    except (ValueError, KeyError, TypeError):
        print("Không khởi động được trình cài đặt.", file=sys.stderr)
        return 1
    return browser.show_window(url, token, "senos-installer")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="senos-install", description="Cài đặt SenOS")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--demo", action="store_true", help="xem thử với dữ liệu mẫu")
    parser.add_argument("--source", type=Path, default=Path("/"), help=argparse.SUPPRESS)
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("list-disks", help="liệt kê ổ đĩa")
    web = commands.add_parser("serve", help="chạy máy chủ cho giao diện đồ họa")
    web.add_argument("--port", type=int, default=0)
    web.add_argument("--open", action="store_true", help="tự mở cửa sổ trình duyệt")
    web.add_argument("--demo", action="store_true", default=argparse.SUPPRESS)
    commands.add_parser("gui", help="mở trình cài đặt đồ họa")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "gui":
        return gui()
    terminal = args.command is None
    service = InstallerService(
        demo=args.demo,
        source=args.source,
        listener=print if terminal else None,
        demo_delay=0.05 if terminal else 0.35,
    )
    try:
        if args.command == "list-disks":
            return list_disks_command(service)
        if not args.demo and os.geteuid() != 0:
            print("Cần quyền quản trị. Hãy chạy: sudo senos-install", file=sys.stderr)
            return 1
        if args.command == "serve":
            return serve(service, args)
        return interactive(service)
    except KeyboardInterrupt:
        print("\nĐã hủy.")
        return 130
    except (CommandError, OSError, ValueError) as exc:
        print(f"Lỗi: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
