"""``senos-android``: set up and drive the Android layer."""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from collections.abc import Callable
from pathlib import Path

from senos import __version__
from senos.android import background, provision
from senos.android.waydroid import AndroidError, Waydroid
from senos.common import hardware
from senos.common.lock import single_instance
from senos.common.notify import notify
from senos.common.runner import CommandError

CERTIFY_URL = "https://www.google.com/android/uncertified"
ANDROID_ID_SCRIPT = (
    "sqlite3 /data/data/*/*/gservices.db 'select value from main where name = \"android_id\";'"
)
PLAY_STORE = "com.android.vending"


def _require_root() -> None:
    if os.geteuid() != 0:
        raise AndroidError("Lệnh này cần quyền quản trị. Thêm sudo ở đầu lệnh.")


def binder_available(root: Path = Path("/")) -> bool:
    try:
        filesystems = (root / "proc/filesystems").read_text(encoding="utf-8")
    except OSError:
        filesystems = ""
    return (
        "binder" in filesystems.split()
        or (root / "dev/binderfs").is_dir()
        or (root / "dev/binder").exists()
    )


def arm_advice(vendor: str) -> str:
    library = "libndk" if vendor == "amd" else "libhoudini"
    return (
        f"Ứng dụng chỉ có mã ARM cần lớp dịch. Với CPU của bạn nên thử {library}. "
        "Đây là thành phần độc quyền nên SenOS không kèm theo; xem docs/ANDROID.md."
    )


def doctor(android: Waydroid, root: Path = Path("/")) -> list[tuple[bool, str, str]]:
    """Return ``(passed, check, advice)`` for everything Android depends on."""
    gpus = hardware.gpu_vendors(root)
    results = [
        (android.installed, "Đã cài Waydroid", "sudo pacman -S waydroid android-tools"),
        (binder_available(root), "Nhân Linux có binder", "Khởi động bằng nhân linux-zen"),
        (
            android.initialized,
            "Android đã được thiết lập",
            "đợi SenOS tự tải xong (senos-android status) hoặc chạy: sudo senos-android setup",
        ),
        (
            "nvidia" not in gpus or len(gpus) > 1,
            "Card đồ họa tương thích",
            "Waydroid chưa tăng tốc được trên driver NVIDIA",
        ),
        (shutil.which("adb") is not None, "Có công cụ adb", "sudo pacman -S android-tools"),
    ]
    if android.installed and android.initialized:
        try:
            running = android.session_running()
        except CommandError:
            running = False
        results.append((running, "Phiên Android đang chạy", "senos-android start"))
    return results


def setup(android: Waydroid, *, vanilla: bool, force: bool) -> None:
    _require_root()
    if not android.installed:
        raise AndroidError("Chưa cài Waydroid. Chạy: sudo pacman -S waydroid android-tools")
    if not binder_available():
        raise AndroidError("Nhân đang chạy không có binder. Hãy dùng nhân linux-zen.")
    if Path("/run/archiso").is_dir():
        raise AndroidError("Hãy cài SenOS vào ổ đĩa trước, USB không đủ chỗ cho Android.")
    if android.initialized and not force:
        print("Android đã được thiết lập. Dùng --force để tải lại.")
    else:
        command = ["waydroid", "init", "-s", "VANILLA" if vanilla else "GAPPS"]
        if force:
            command.append("-f")
        print("Đang tải hình ảnh Android từ máy chủ Waydroid (khoảng 1 GB)...")
        android.runner.run(command, on_line=print)
    android.runner.run(("systemctl", "enable", "--now", "waydroid-container.service"))
    print("\nXong. Mở Android: senos-android open")
    if not vanilla:
        print("Để dùng CH Play, bấm 'Đăng ký CH Play' trong menu ứng dụng.")


def certify(android: Waydroid, *, id_only: bool = False) -> None:
    _require_root()
    android.require_ready()
    result = android.runner.run(
        ("waydroid", "shell", "--", "sh", "-c", ANDROID_ID_SCRIPT), check=False, timeout=60
    )
    android_id = result.stdout.strip()
    if not android_id.isdigit():
        raise AndroidError(
            "Chưa đọc được Android ID. Hãy mở Android (senos-android open), "
            "đợi vài phút rồi chạy lại lệnh này."
        )
    if id_only:
        print(android_id)
        return
    print(f"Android ID của máy: {android_id}")
    print(f"Đăng ký mã này bằng tài khoản Google tại: {CERTIFY_URL}")
    print("Sau vài phút, chạy 'senos-android stop' rồi mở lại Android.")


def register(android: Waydroid) -> None:
    """Read the Android ID behind a graphical password prompt and open Google's form."""
    android.require_ready()
    result = android.runner.run(
        ("pkexec", "/usr/bin/senos-android", "certify", "--id-only"), check=False, timeout=300
    )
    android_id = result.stdout.strip()
    if not result.ok or not android_id.isdigit():
        cancelled = result.returncode in (126, 127)
        reason = result.stderr.strip().removeprefix("Lỗi: ")
        raise AndroidError(
            "Đã hủy, chưa có gì thay đổi."
            if cancelled
            else reason or "Chưa đọc được Android ID. Mở Android vài phút rồi thử lại."
        )
    android.spawn(["wl-copy", android_id])
    android.spawn(["xdg-open", CERTIFY_URL])
    notify(
        android.runner,
        "Đăng ký CH Play",
        f"Android ID {android_id} đã được chép. Dán vào trang Google vừa mở, đăng nhập "
        "rồi đợi vài phút, sau đó mở lại Android.",
        key="senos-android",
    )


def _open_ui(
    android: Waydroid, action: Callable[[], None], state: Path = provision.STATE_FILE
) -> None:
    """Used by desktop icons: say what is going on instead of failing silently."""
    try:
        if not android.initialized:
            progress = provision.read(state)
            if progress is None and android.installed:
                # The installer did not prepare this machine: start the service (password prompt).
                android.runner.run(
                    ("pkexec", "systemctl", "start", "--no-block", provision.UNIT),
                    check=False,
                    timeout=120,
                )
                raise AndroidError("SenOS đang bắt đầu tải Android ở nền (khoảng 1 GB).")
            raise AndroidError(provision.explain(android, progress))
        action()
    except (AndroidError, CommandError) as exc:
        if not sys.stdin.isatty():
            notify(android.runner, "Android", str(exc), key="senos-android")
        raise


def _autostart(android: Waydroid, state: Path) -> int:
    runtime = Path(os.environ.get("XDG_RUNTIME_DIR") or "")
    instance = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", "")
    if not runtime.is_absolute() or not instance:
        print("Lệnh autostart chỉ chạy bên trong desktop SenOS.", file=sys.stderr)
        return 1
    with single_instance(runtime / f"senos-android-{instance}.lock") as first:
        if first:
            background.autostart(
                android,
                state=state,
                memory=hardware.memory_bytes(),
                battery=hardware.battery_percent(),
                opted_out=background.opt_out_file().exists(),
            )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="senos-android", description="Android trên SenOS")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("provision", help="tải và chuẩn bị Android (dịch vụ nền tự chạy)")
    commands.add_parser("register", help="đăng ký CH Play bằng vài cú bấm")
    commands.add_parser("autostart", help="chuẩn bị sẵn Android khi đăng nhập (desktop tự chạy)")
    keep = commands.add_parser(
        "keep-ready", help="bật tắt việc khởi động Android sẵn khi đăng nhập"
    )
    keep.add_argument("state", choices=("on", "off"))
    install = commands.add_parser("setup", help="tải và thiết lập Android (cần sudo)")
    install.add_argument("--vanilla", action="store_true", help="không kèm dịch vụ Google")
    install.add_argument("--force", action="store_true", help="thiết lập lại từ đầu")
    for name, text in (
        ("open", "mở màn hình Android"),
        ("play", "mở CH Play"),
        ("start", "khởi động phiên Android"),
        ("stop", "dừng phiên Android"),
        ("status", "xem trạng thái"),
        ("apps", "liệt kê ứng dụng"),
        ("doctor", "chẩn đoán sự cố"),
    ):
        commands.add_parser(name, help=text)
    certify_parser = commands.add_parser("certify", help="lấy mã đăng ký Google Play (cần sudo)")
    certify_parser.add_argument("--id-only", action="store_true", help="chỉ in Android ID")
    launch = commands.add_parser("launch", help="mở một ứng dụng")
    launch.add_argument("package")
    windows = commands.add_parser("desktop-mode", help="mỗi ứng dụng một cửa sổ")
    windows.add_argument("state", choices=("on", "off"))
    return parser


def run(args: argparse.Namespace, android: Waydroid, state: Path = provision.STATE_FILE) -> int:
    command = args.command
    if command == "setup":
        setup(android, vanilla=args.vanilla, force=args.force)
    elif command == "provision":
        _require_root()
        return provision.run(state, lambda: setup(android, vanilla=False, force=False))
    elif command == "register":
        register(android)
    elif command == "autostart":
        return _autostart(android, state)
    elif command == "keep-ready":
        background.set_keep_ready(background.opt_out_file(), args.state == "on")
        print("Android sẽ khởi động sẵn khi đăng nhập." if args.state == "on" else "Đã tắt.")
    elif command == "certify":
        certify(android, id_only=args.id_only)
    elif command == "open":
        _open_ui(android, android.show_full_ui, state)
    elif command == "play":
        _open_ui(android, lambda: android.launch(PLAY_STORE), state)
    elif command == "launch":
        android.launch(args.package)
    elif command == "start":
        android.ensure_running(print)
        print("Android đang chạy.")
    elif command == "stop":
        android.require_ready()
        android.stop()
    elif command == "status":
        if not android.installed or not android.initialized:
            print(provision.explain(android, provision.read(state)))
            return 1
        for key, value in android.status().items():
            print(f"{key}: {value}")
    elif command == "apps":
        android.ensure_running(print)
        print("\n".join(sorted(android.installed_packages())))
    elif command == "desktop-mode":
        android.set_multi_windows(args.state == "on")
        print("Đã đổi chế độ. Mở lại Android để áp dụng.")
    elif command == "doctor":
        results = doctor(android)
        for passed, check, advice in results:
            mark = "[ ĐẠT ]" if passed else "[ LỖI ]"
            print(f"{mark} {check}" + ("" if passed else f": {advice}"))
        print(arm_advice(hardware.cpu_vendor()))
        return 0 if all(passed for passed, _, _ in results) else 1
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return run(args, Waydroid())
    except KeyboardInterrupt:
        return 130
    except (AndroidError, CommandError, OSError) as exc:
        print(f"Lỗi: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
