"""``senos-pkg``: inspect and install Android packages."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from senos import __version__
from senos.android.waydroid import AndroidError
from senos.common.runner import CommandError
from senos.pkg.inspect import PackageError, PackageInfo, inspect, select_apks, warnings_for
from senos.pkg.install import PackageInstaller, cache_dir
from senos.pkg.web import PackageService, create_app
from senos.webui import browser

MIB = 1024 * 1024


def summary(info: PackageInfo) -> str:
    lines = [
        f"Ứng dụng : {info.label}",
        f"Tên gói  : {info.package}",
        f"Phiên bản: {info.version_name or 'không rõ'}",
        f"Loại tệp : {info.kind.upper()}, cài {len(select_apks(info))} phần",
        f"Dung lượng: {info.install_size / MIB:,.1f} MiB",
        f"Chip     : {', '.join(info.abis) or 'mọi loại'}",
    ]
    if info.obbs:
        lines.append("Dữ liệu  : " + ", ".join(obb.filename for obb in info.obbs))
    if info.permissions:
        lines.append(f"Quyền ({len(info.permissions)}):")
        lines += [f"  - {name}" for name in info.permissions]
    lines += [f"Lưu ý: {warning}" for warning in warnings_for(info)]
    return "\n".join(lines)


def open_window(path: Path) -> int:
    service = PackageService(path.resolve())
    app = create_app(service)
    server = threading.Thread(target=app.serve, kwargs={"exit_when_idle": False}, daemon=True)
    server.start()
    try:
        browser.show_window(app.url, app.token, "senos-pkg")
    finally:
        # Closing the window must not cut an installation in half.
        if service.busy and shutil.which("notify-send"):
            subprocess.run(
                ["notify-send", "SenOS", "Vẫn đang cài ứng dụng Android..."], check=False
            )
        service.wait()
        app.server.shutdown()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="senos-pkg", description="Cài ứng dụng Android")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (
        ("info", "xem thông tin gói"),
        ("install", "cài gói từ dòng lệnh"),
        ("open", "mở cửa sổ cài đặt"),
    ):
        command = commands.add_parser(name, help=text)
        command.add_argument("file", type=Path, help="tệp .apk, .xapk, .apks hoặc .apkm")
        if name == "install":
            command.add_argument("-y", "--yes", action="store_true", help="không hỏi lại")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "open":
            return open_window(args.file)
        info = inspect(args.file, cache_dir())
        print(summary(info))
        if args.command == "info":
            return 0
        if not args.yes and input("\nCài ứng dụng này? [c/K]: ").strip().lower() not in (
            "c",
            "co",
            "có",
            "y",
            "yes",
        ):
            print("Đã hủy.")
            return 1
        outcome = PackageInstaller().install(info, lambda message, _percent: print(message))
        print(outcome.message)
        return 0 if outcome.confirmed else 3
    except KeyboardInterrupt:
        print("\nĐã hủy.")
        return 130
    except (AndroidError, PackageError, CommandError, OSError) as exc:
        print(f"Lỗi: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
