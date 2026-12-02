"""Runner, hardware detection and preflight checks."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from fakes import write
from senos.common import hardware
from senos.common.runner import CommandError, Runner
from senos.installer import preflight
from senos.installer.disks import demo_disks

PYTHON = sys.executable


def test_runner_captures_output_with_a_fixed_locale() -> None:
    result = Runner().run([PYTHON, "-c", "import os; print(os.environ['LC_ALL'])"])
    assert result.ok and result.stdout.strip() == "C.UTF-8"


def test_runner_never_uses_a_shell() -> None:
    result = Runner().run([PYTHON, "-c", "import sys; print(sys.argv[1])", "$(id); `id`"])
    assert result.stdout.strip() == "$(id); `id`"


def test_runner_streams_lines_and_merges_stderr() -> None:
    lines: list[str] = []
    code = "import sys; print('a', flush=True); print('b', file=sys.stderr)"
    Runner().run([PYTHON, "-c", code], on_line=lines.append)
    assert sorted(lines) == ["a", "b"]


@pytest.mark.parametrize("stream", [True, False])
def test_runner_passes_input_or_closes_stdin(stream: bool) -> None:
    code = "import sys; print(repr(sys.stdin.read()))"
    sink = (lambda _line: None) if stream else None
    assert Runner().run([PYTHON, "-c", code], input_text="x", on_line=sink).stdout == "'x'" + (
        "" if stream else "\n"
    )
    assert "''" in Runner().run([PYTHON, "-c", code], on_line=sink).stdout


@pytest.mark.parametrize("stream", [True, False])
def test_runner_errors(stream: bool) -> None:
    sink = (lambda _line: None) if stream else None
    with pytest.raises(CommandError) as failure:
        Runner().run([PYTHON, "-c", "print('why'); raise SystemExit(3)"], on_line=sink)
    assert failure.value.returncode == 3 and "why" in str(failure.value)
    assert Runner().run([PYTHON, "-c", "raise SystemExit(3)"], check=False).returncode == 3
    with pytest.raises(CommandError) as timeout:
        Runner().run([PYTHON, "-c", "import time; time.sleep(9)"], timeout=0.3, on_line=sink)
    assert timeout.value.returncode == 124
    with pytest.raises(CommandError) as missing:
        Runner().run(["senos-no-such-program"], on_line=sink)
    assert missing.value.returncode == 127


def test_runner_reports_a_file_that_may_not_be_run(tmp_path: Path) -> None:
    script = write(tmp_path / "tool", "#!/bin/sh\n")
    with pytest.raises(CommandError) as refused:
        Runner().run([str(script)])
    assert refused.value.returncode == 126


def test_hardware_detection(tmp_path: Path) -> None:
    devices = (("0x030000", "0x8086"), ("0x030200", "0x10de"), ("0x020000", "0x10ec"))
    for index, (kind, vendor) in enumerate(devices):
        write(tmp_path / f"sys/bus/pci/devices/0000:0{index}:00.0/class", kind + "\n")
        write(tmp_path / f"sys/bus/pci/devices/0000:0{index}:00.0/vendor", vendor + "\n")
    write(tmp_path / "proc/cpuinfo", "vendor_id\t: AuthenticAMD\n")
    write(tmp_path / "proc/meminfo", "MemTotal:        8000000 kB\n")
    write(tmp_path / "sys/class/power_supply/BAT0/type", "Battery\n")
    write(tmp_path / "sys/class/power_supply/BAT0/capacity", "31\n")
    write(tmp_path / "sys/class/power_supply/BAT0/status", "Discharging\n")
    assert set(hardware.gpu_vendors(tmp_path)) == {"intel", "nvidia"}
    assert hardware.cpu_vendor(tmp_path) == "amd"
    assert hardware.memory_bytes(tmp_path) == 8000000 * 1024
    assert not hardware.is_uefi(tmp_path)
    (tmp_path / "sys/firmware/efi").mkdir(parents=True)
    assert hardware.is_uefi(tmp_path)
    assert hardware.battery_percent(tmp_path) == (31, True)


def test_hardware_detection_on_an_empty_system(tmp_path: Path) -> None:
    assert not hardware.gpu_vendors(tmp_path)
    assert hardware.memory_bytes(tmp_path) == 0
    assert hardware.battery_percent(tmp_path) is None


def good_system(root: Path, memory_kb: int = 8_000_000) -> Path:
    (root / "sys/firmware/efi").mkdir(parents=True)
    (root / "run/archiso").mkdir(parents=True)
    write(root / "usr/share/senos/manifest.json", "{}")
    write(root / "proc/meminfo", f"MemTotal: {memory_kb} kB\n")
    return root


def statuses(root: Path, **kwargs: object) -> dict[str, str]:
    options = {"euid": lambda: 0, "which": lambda t: f"/usr/bin/{t}", "online": lambda: True}
    options.update(kwargs)
    return {c.id: c.status for c in preflight.run_checks(demo_disks(), source=root, **options)}


def test_preflight_passes_on_a_good_system(tmp_path: Path) -> None:
    assert set(statuses(good_system(tmp_path)).values()) == {"ok"}


@pytest.mark.parametrize(
    ("check", "kwargs"),
    [
        ("root", {"euid": lambda: 1000}),
        ("tools", {"which": lambda _tool: None}),
        ("network", {"online": lambda: False}),
    ],
)
def test_preflight_blocking_failures(tmp_path: Path, check: str, kwargs: dict) -> None:
    assert statuses(good_system(tmp_path), **kwargs)[check] == "fail"


def test_preflight_needs_uefi_and_the_image(tmp_path: Path) -> None:
    result = statuses(tmp_path)
    assert result["uefi"] == result["image"] == result["memory"] == "fail"
    assert result["live"] == "warn"


@pytest.mark.parametrize(
    ("memory_kb", "status"), [(1_000_000, "fail"), (2_000_000, "warn"), (3_900_000, "ok")]
)
def test_preflight_memory_levels(tmp_path: Path, memory_kb: int, status: str) -> None:
    assert statuses(good_system(tmp_path, memory_kb))["memory"] == status


def test_demo_checks_have_no_blocker() -> None:
    assert preflight.blocking(preflight.demo_checks()) == []
