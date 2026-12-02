"""Add or remove the CachyOS repositories and kernel on an installed SenOS.

The repositories are changed by CachyOS's own script, the method their wiki
documents, so SenOS does not duplicate key ids, package versions or repository
layouts that change over time. Using it means trusting CachyOS with root, exactly
like using their packages does, which is why nothing happens without a typed
confirmation.

The SenOS kernel (linux-zen) and its boot entry are always kept as a way back.
"""

from __future__ import annotations

import io
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
from collections.abc import Callable, Sequence
from pathlib import Path

from senos.common.runner import Runner
from senos.optimize.errors import OptimizeError
from senos.optimize.system import cachyos_enabled

SCRIPT_URL = "https://mirror.cachyos.org/cachyos-repo.tar.xz"
MAX_DOWNLOAD = 5 * 1024 * 1024
KERNEL_PACKAGES = ("linux-cachyos", "linux-cachyos-headers")
ZEN_ENTRY = "boot/loader/entries/senos.conf"
CACHY_ENTRY = "boot/loader/entries/senos-cachyos.conf"
LOADER_CONFIG = "boot/loader/loader.conf"

# Runs a command attached to the user's terminal and returns its exit status.
Terminal = Callable[[Sequence[str], Path | None], int]
Fetch = Callable[[str], bytes]


def run_in_terminal(argv: Sequence[str], cwd: Path | None) -> int:
    return subprocess.run(list(argv), cwd=cwd, check=False).returncode


def download(url: str) -> bytes:
    if not url.startswith("https://"):
        raise OptimizeError("Chỉ tải qua HTTPS")
    try:
        with urllib.request.urlopen(url, timeout=60) as response:
            if not response.geturl().startswith("https://"):
                raise OptimizeError("Máy chủ chuyển hướng sang kết nối không an toàn")
            data: bytes = response.read(MAX_DOWNLOAD + 1)
    except OSError as exc:
        raise OptimizeError(f"Không tải được {url}: {exc}") from exc
    if len(data) > MAX_DOWNLOAD:
        raise OptimizeError("Tệp tải về lớn bất thường")
    return data


def unpack_script(data: bytes, directory: Path) -> Path:
    """Extract the archive and return the directory holding the script."""
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:xz") as archive:
            archive.extractall(directory, filter="data")
    except (tarfile.TarError, OSError, EOFError) as exc:
        raise OptimizeError(f"Gói script bị hỏng hoặc không an toàn: {exc}") from exc
    script = directory / "cachyos-repo" / "cachyos-repo.sh"
    if not script.is_file():
        raise OptimizeError("Gói tải về không có cachyos-repo.sh, CachyOS có thể đã đổi cách cài")
    return script.parent


def kernel_entry(zen_entry: str) -> str:
    """Derive the CachyOS boot entry from SenOS's own, keeping its options."""
    options = next((line for line in zen_entry.splitlines() if line.startswith("options ")), "")
    if "root=" not in options:
        raise OptimizeError("Mục khởi động SenOS không có thông tin phân vùng hệ thống")
    return (
        "title   SenOS (nhân CachyOS)\n"
        "linux   /vmlinuz-linux-cachyos\n"
        "initrd  /initramfs-linux-cachyos.img\n"
        f"{options}\n"
    )


def set_default_entry(root: Path, entry: str) -> None:
    config = root / LOADER_CONFIG
    lines = config.read_text(encoding="utf-8").splitlines()
    lines = [line for line in lines if not line.startswith("default ")]
    config.write_text("\n".join([f"default {entry}", *lines]) + "\n", encoding="utf-8")


class CachyOS:
    def __init__(
        self,
        runner: Runner | None = None,
        *,
        root: Path = Path("/"),
        terminal: Terminal = run_in_terminal,
        fetch: Fetch = download,
        say: Callable[[str], None] = print,
    ) -> None:
        self.runner = runner or Runner()
        self.root = root
        self.terminal = terminal
        self.fetch = fetch
        self.say = say

    def _check_system(self) -> None:
        if (self.root / "run/archiso").is_dir():
            raise OptimizeError("Hãy cài SenOS vào ổ đĩa trước, không đổi kho trên USB")
        for needed in (ZEN_ENTRY, LOADER_CONFIG, "etc/pacman.conf"):
            if not (self.root / needed).is_file():
                raise OptimizeError(f"Không thấy /{needed}. Công cụ chỉ chạy trên SenOS đã cài")

    def _must(self, argv: Sequence[str], cwd: Path | None = None) -> None:
        status = self.terminal(argv, cwd)
        if status != 0:
            raise OptimizeError(f"Lệnh '{' '.join(argv)}' dừng với mã {status}")

    def _repo_script(self, action: str) -> None:
        self.say(f"Đang tải {SCRIPT_URL}")
        with tempfile.TemporaryDirectory(prefix="senos-cachyos-") as temporary:
            folder = unpack_script(self.fetch(SCRIPT_URL), Path(temporary))
            # The script refers to its helper files relative to the working directory.
            self._must(("bash", "./cachyos-repo.sh", action), folder)

    def enable(self, *, kernel: bool) -> None:
        self._check_system()
        original = self.root / "etc/pacman.conf"
        backup = self.root / "etc/pacman.conf.senos-backup"
        if not cachyos_enabled(self.root):
            shutil.copyfile(original, backup)
            self._repo_script("--install")
            if not cachyos_enabled(self.root):
                raise OptimizeError(
                    "Script chạy xong nhưng kho CachyOS chưa được thêm (CPU không hỗ trợ?)"
                )
        else:
            self.say("Kho CachyOS đã có sẵn.")
        if kernel:
            self._install_kernel()

    def _install_kernel(self) -> None:
        # -Syu, not -S: installing against fresh databases must upgrade everything.
        self._must(("pacman", "-Syu", "--needed", *KERNEL_PACKAGES))
        for name in ("boot/vmlinuz-linux-cachyos", "boot/initramfs-linux-cachyos.img"):
            if not (self.root / name).is_file():
                raise OptimizeError(f"Thiếu /{name}. Máy vẫn khởi động bằng nhân SenOS cũ")
        entry = kernel_entry((self.root / ZEN_ENTRY).read_text(encoding="utf-8"))
        (self.root / CACHY_ENTRY).write_text(entry, encoding="utf-8")
        set_default_entry(self.root, "senos-cachyos.conf")
        self.say("Đã đặt nhân CachyOS làm mặc định. Nhân linux-zen vẫn có trong menu khởi động.")

    def disable(self) -> None:
        self._check_system()
        # Point the boot loader back first: this must hold even if a later step fails.
        set_default_entry(self.root, "senos.conf")
        (self.root / CACHY_ENTRY).unlink(missing_ok=True)
        installed = [
            name
            for name in KERNEL_PACKAGES
            if self.runner.run(("pacman", "-Qq", name), check=False, timeout=30).ok
        ]
        if installed:
            self._must(("pacman", "-Rns", *installed))
        if cachyos_enabled(self.root):
            self._repo_script("--remove")
