"""``senos-optimize``, ``senos-game`` and the tuning files for installed machines."""

from __future__ import annotations

import io
import os
import subprocess
import tarfile
import tomllib
import urllib.request
from collections.abc import Sequence
from pathlib import Path

import pytest

from fakes import FakeRunner
from senos.optimize import cachyos, cli, scheduler, system
from senos.optimize.errors import OptimizeError

ROOT = Path(__file__).resolve().parent.parent
TUNING = ROOT / "rootfs/installed/etc"
LOADER_HELP = """Subdirectories of glibc-hwcaps directories, in priority order:
  x86-64-v4
  x86-64-v3 (supported, searched)
  x86-64-v2 (supported, searched)
"""
ZEN_ENTRY = (
    "title SenOS\nlinux /vmlinuz-linux-zen\ninitrd /initramfs-linux-zen.img\n"
    "options root=UUID=1234 rw rootflags=subvol=@ quiet zswap.enabled=0\n"
)
KERNEL_FILES = ("boot/vmlinuz-linux-cachyos", "boot/initramfs-linux-cachyos.img")


def put(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


# -- status -------------------------------------------------------------------


def test_isa_level() -> None:
    assert system.parse_isa_level(LOADER_HELP) == "x86-64-v3"
    assert system.parse_isa_level("  x86-64-v2\n") == "x86-64"
    assert system.isa_level(FakeRunner(fail=[system.DYNAMIC_LOADER])) == "không rõ"


def test_status_reads_the_running_system(tmp_path: Path) -> None:
    put(tmp_path / "proc/sys/kernel/osrelease", "6.18.1-zen1\n")
    put(tmp_path / "proc/swaps", "Filename Type\n/dev/zram0 partition\n")
    put(tmp_path / "sys/module/zswap/parameters/enabled", "N\n")
    put(tmp_path / "sys/kernel/sched_ext/state", "enabled\n")
    put(tmp_path / "sys/kernel/sched_ext/root/ops", "bpfland\n")
    put(tmp_path / "etc/pacman.conf", "#[cachyos]\n[core]\n")
    runner = FakeRunner(replies={system.DYNAMIC_LOADER: LOADER_HELP})
    assert dict(system.status(runner, tmp_path)) == {
        "Nhân": "6.18.1-zen1",
        "Mức CPU": "x86-64-v3",
        "Bộ lập lịch": "bpfland",
        "zram": "đang bật",
        "zswap": "đang tắt",
        "Kho CachyOS": "chưa thêm",
    }


@pytest.mark.parametrize("section", ["cachyos", "cachyos-v3", "cachyos-core-znver4"])
def test_cachyos_repository_detection(tmp_path: Path, section: str) -> None:
    put(tmp_path / "etc/pacman.conf", f"[options]\n[{section}]\nInclude = x\n")
    assert system.cachyos_enabled(tmp_path)


# -- scheduler ----------------------------------------------------------------


@pytest.fixture
def sched_root(tmp_path: Path) -> Path:
    (tmp_path / "sys/kernel/sched_ext").mkdir(parents=True)
    put(tmp_path / "usr/bin/scx_loader", "")
    return tmp_path


def test_enable_scheduler_keeps_other_settings(sched_root: Path) -> None:
    config = put(
        sched_root / scheduler.CONFIG,
        'default_sched = "scx_old"\n[scheds.scx_lavd]\ngaming_mode = ["--performance"]\n',
    )
    runner = FakeRunner()
    scheduler.enable(runner, "lavd", sched_root)
    parsed = tomllib.loads(config.read_text(encoding="utf-8"))
    assert parsed["default_sched"] == "scx_lavd" and parsed["default_mode"] == "Auto"
    assert parsed["scheds"]["scx_lavd"]["gaming_mode"] == ["--performance"]
    assert runner.calls == [
        ("systemctl", "enable", "scx_loader.service"),
        ("systemctl", "restart", "scx_loader.service"),
    ]


def test_scheduler_requirements(tmp_path: Path, sched_root: Path) -> None:
    with pytest.raises(OptimizeError, match="Chọn một trong"):
        scheduler.enable(FakeRunner(), "bore", sched_root)
    with pytest.raises(OptimizeError, match="sched-ext"):
        scheduler.enable(FakeRunner(), "lavd", tmp_path / "old-kernel")
    (sched_root / "usr/bin/scx_loader").unlink()
    with pytest.raises(OptimizeError, match="Thiếu gói"):
        scheduler.enable(FakeRunner(), "lavd", sched_root)


# -- download and unpack ------------------------------------------------------


def archive(members: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:xz") as tar:
        for name, text in members.items():
            data = text.encode()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


GOOD_ARCHIVE = archive({"cachyos-repo/cachyos-repo.sh": "#!/bin/bash\n"})


def test_unpack_script(tmp_path: Path) -> None:
    assert cachyos.unpack_script(GOOD_ARCHIVE, tmp_path) == tmp_path / "cachyos-repo"


@pytest.mark.parametrize(
    "data",
    [b"<html>not found</html>", archive({"../escape": "x"}), archive({"other/file": "x"})],
)
def test_bad_archives_are_refused(tmp_path: Path, data: bytes) -> None:
    target = tmp_path / "work"
    target.mkdir()
    with pytest.raises(OptimizeError):
        cachyos.unpack_script(data, target)
    assert not (tmp_path / "escape").exists()


class Response(io.BytesIO):
    def __init__(self, data: bytes, url: str) -> None:
        super().__init__(data)
        self.url = url

    def geturl(self) -> str:
        return self.url


@pytest.mark.parametrize(
    ("data", "final", "message"),
    [
        (b"x", "http://mirror.example/x", "không an toàn"),
        (b"x" * (cachyos.MAX_DOWNLOAD + 1), "https://mirror.example/x", "lớn bất thường"),
    ],
)
def test_download_limits(
    monkeypatch: pytest.MonkeyPatch, data: bytes, final: str, message: str
) -> None:
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: Response(data, final))
    with pytest.raises(OptimizeError, match=message):
        cachyos.download("https://mirror.example/x")


def test_download(monkeypatch: pytest.MonkeyPatch) -> None:
    url = "https://mirror.example/x"
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: Response(b"ok", url))
    assert cachyos.download(url) == b"ok"
    with pytest.raises(OptimizeError, match="HTTPS"):
        cachyos.download("http://mirror.example/x")

    def offline(*args: object, **kwargs: object) -> None:
        raise OSError("mất mạng")

    monkeypatch.setattr(urllib.request, "urlopen", offline)
    with pytest.raises(OptimizeError, match="mất mạng"):
        cachyos.download(url)


# -- CachyOS repositories and kernel ------------------------------------------


class Machine:
    """An installed SenOS on disk, with the effects of pacman and the script."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.commands: list[tuple[str, ...]] = []
        self.failing = ""
        self.script_adds_repository = True
        self.kernel_files_appear = True
        put(root / cachyos.ZEN_ENTRY, ZEN_ENTRY)
        put(root / cachyos.LOADER_CONFIG, "default senos.conf\ntimeout 3\n")
        put(root / "etc/pacman.conf", "[options]\n[core]\n")
        self.runner = FakeRunner()
        self.tool = cachyos.CachyOS(
            self.runner,
            root=root,
            terminal=self.terminal,
            fetch=lambda url: GOOD_ARCHIVE,
            say=lambda text: None,
        )

    def terminal(self, argv: Sequence[str], cwd: Path | None) -> int:
        command = tuple(argv)
        self.commands.append(command)
        if self.failing and self.failing in command:
            return 1
        if command[0] == "bash":
            assert cwd is not None and (cwd / "cachyos-repo.sh").is_file()
            repository = "[cachyos]\n" if command[-1] == "--install" else ""
            if self.script_adds_repository:
                put(self.root / "etc/pacman.conf", f"[options]\n{repository}[core]\n")
        elif command[1] == "-Syu" and self.kernel_files_appear:
            for name in KERNEL_FILES:
                put(self.root / name, "kernel")
        return 0

    @property
    def default_entry(self) -> str:
        return (self.root / cachyos.LOADER_CONFIG).read_text().splitlines()[0]


@pytest.fixture
def machine(tmp_path: Path) -> Machine:
    return Machine(tmp_path)


def test_enable_adds_repository_then_kernel(machine: Machine) -> None:
    machine.tool.enable(kernel=True)
    assert machine.commands == [
        ("bash", "./cachyos-repo.sh", "--install"),
        ("pacman", "-Syu", "--needed", "linux-cachyos", "linux-cachyos-headers"),
    ]
    entry = (machine.root / cachyos.CACHY_ENTRY).read_text()
    assert "linux   /vmlinuz-linux-cachyos\n" in entry
    assert "options root=UUID=1234 rw rootflags=subvol=@ quiet zswap.enabled=0\n" in entry
    assert machine.default_entry == "default senos-cachyos.conf"
    # The way back is untouched.
    assert (machine.root / cachyos.ZEN_ENTRY).read_text() == ZEN_ENTRY
    assert (machine.root / "etc/pacman.conf.senos-backup").read_text() == "[options]\n[core]\n"


def test_enable_repository_only(machine: Machine) -> None:
    machine.tool.enable(kernel=False)
    assert len(machine.commands) == 1 and machine.default_entry == "default senos.conf"


def test_second_run_does_not_repeat_the_script(machine: Machine) -> None:
    machine.tool.enable(kernel=False)
    machine.commands.clear()
    machine.tool.enable(kernel=True)
    assert [command[0] for command in machine.commands] == ["pacman"]


@pytest.mark.parametrize(
    ("failing", "repository", "files", "message"),
    [
        ("--install", True, True, "dừng với mã"),
        ("", False, True, "chưa được thêm"),
        ("-Syu", True, True, "dừng với mã"),
        ("", True, False, "nhân SenOS cũ"),
    ],
)
def test_failures_keep_the_working_kernel(
    machine: Machine, failing: str, repository: bool, files: bool, message: str
) -> None:
    machine.failing = failing
    machine.script_adds_repository = repository
    machine.kernel_files_appear = files
    with pytest.raises(OptimizeError, match=message):
        machine.tool.enable(kernel=True)
    assert machine.default_entry == "default senos.conf"
    assert not (machine.root / cachyos.CACHY_ENTRY).exists()


def test_refuses_the_usb_system_and_foreign_systems(machine: Machine) -> None:
    (machine.root / "run/archiso").mkdir(parents=True)
    with pytest.raises(OptimizeError, match="USB"):
        machine.tool.enable(kernel=True)
    (machine.root / "run/archiso").rmdir()
    (machine.root / cachyos.ZEN_ENTRY).unlink()
    with pytest.raises(OptimizeError, match="SenOS đã cài"):
        machine.tool.disable()
    assert machine.commands == []


def test_disable_returns_to_senos(machine: Machine) -> None:
    machine.tool.enable(kernel=True)
    machine.commands.clear()
    machine.tool.disable()
    assert machine.commands == [
        ("pacman", "-Rns", "linux-cachyos", "linux-cachyos-headers"),
        ("bash", "./cachyos-repo.sh", "--remove"),
    ]
    assert machine.default_entry == "default senos.conf"
    assert not (machine.root / cachyos.CACHY_ENTRY).exists()
    assert not system.cachyos_enabled(machine.root)


def test_disable_restores_the_boot_default_even_when_pacman_fails(machine: Machine) -> None:
    machine.tool.enable(kernel=True)
    machine.failing = "-Rns"
    with pytest.raises(OptimizeError):
        machine.tool.disable()
    assert machine.default_entry == "default senos.conf"


def test_boot_entry_needs_a_root_device() -> None:
    with pytest.raises(OptimizeError, match="phân vùng"):
        cachyos.kernel_entry("title SenOS\n")


# -- command line -------------------------------------------------------------


def invoke(machine: Machine, *argv: str, answer: str = "") -> int:
    return cli.run(
        cli.build_parser().parse_args(argv),
        runner=machine.runner,
        cachyos=machine.tool,
        root=machine.root,
        ask=lambda prompt: answer,
    )


@pytest.mark.parametrize("answer", ["", "yes", "them cachyos", "THEM CACHYOS "])
def test_nothing_happens_without_the_exact_phrase(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, answer: str
) -> None:
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    assert invoke(machine, "cachyos", "enable", answer=answer) == 1
    assert invoke(machine, "cachyos", "disable", answer=answer) == 1
    assert machine.commands == []


def test_typed_confirmation(machine: Machine, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    machine.runner.fail.append("pacman")  # the CachyOS kernel is not installed
    assert invoke(machine, "cachyos", "enable", "--no-kernel", answer="THEM CACHYOS") == 0
    assert invoke(machine, "cachyos", "disable", answer="GO CACHYOS") == 0
    assert [command[-1] for command in machine.commands] == ["--install", "--remove"]


@pytest.mark.parametrize(
    "argv", [("cachyos", "enable"), ("cachyos", "disable"), ("scheduler", "lavd")]
)
def test_changes_need_root(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, argv: tuple[str, ...]
) -> None:
    monkeypatch.setattr(os, "geteuid", lambda: 1000)
    with pytest.raises(OptimizeError, match="sudo"):
        invoke(machine, *argv)
    assert machine.commands == [] and machine.runner.calls == []


def test_reading_needs_no_root(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(os, "geteuid", lambda: 1000)
    assert invoke(machine, "status") == 0
    assert invoke(machine, "scheduler", "list") == 0
    shown = capsys.readouterr().out
    assert "Kho CachyOS" in shown and "lavd" in shown


def test_scheduler_off(machine: Machine, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    assert invoke(machine, "scheduler", "off") == 0
    assert machine.runner.calls == [("systemctl", "disable", "--now", "scx_loader.service")]


# -- senos-game ---------------------------------------------------------------


def game(tmp_path: Path, profiles: str, *arguments: str) -> subprocess.CompletedProcess[str]:
    """Run the real script with a stand-in ``powerprofilesctl``."""
    fake = put(
        tmp_path / "bin/powerprofilesctl",
        f'#!/bin/sh\nif [ "$1" = list ]; then printf "{profiles}"; exit 0; fi\necho "held: $*"\n',
    )
    fake.chmod(0o755)
    return subprocess.run(
        ["/usr/bin/env", "bash", str(ROOT / "rootfs/common/usr/bin/senos-game"), *arguments],
        env={"PATH": f"{fake.parent}:/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=False,
    )


def test_game_holds_the_performance_profile(tmp_path: Path) -> None:
    result = game(tmp_path, "  performance:\\n", "mygame", "-novid")
    assert result.stdout == (
        "held: launch --profile performance --reason senos-game -- mygame -novid\n"
    )


def test_game_runs_directly_without_that_profile(tmp_path: Path) -> None:
    result = game(tmp_path, "* balanced:\\n", "echo", "hai  khoảng trắng")
    assert result.stdout == "hai  khoảng trắng\n"


def test_game_needs_a_command(tmp_path: Path) -> None:
    assert game(tmp_path, "").returncode == 2


# -- tuning of installed machines ---------------------------------------------


def settings(path: Path) -> dict[str, str]:
    found = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith(("#", "[")):
            key, _, value = line.partition("=")
            found[key.strip()] = value.strip()
    return found


def test_memory_tuning_is_consistent() -> None:
    sysctl = settings(TUNING / "sysctl.d/90-senos.conf")
    assert all(value.isdigit() for value in sysctl.values())
    assert int(sysctl["vm.dirty_background_bytes"]) < int(sysctl["vm.dirty_bytes"])
    zram = settings(TUNING / "systemd/zram-generator.conf")
    assert zram["compression-algorithm"] == "zstd" and int(zram["swap-priority"]) > 0


def test_tmpfiles_lines_are_complete() -> None:
    text = (TUNING / "tmpfiles.d/senos-performance.conf").read_text(encoding="utf-8")
    lines = [line.split() for line in text.splitlines() if line and not line.startswith("#")]
    assert len(lines) == 4
    for fields in lines:
        assert fields[0] in {"w!", "d"} and fields[1].startswith("/")
        assert len(fields) >= 6
