from __future__ import annotations

from pathlib import Path

import pytest

from fakes import FakeRunner
from senos.installer.preflight import Check
from senos.installer.service import InstallerService

DATA = {"disk": "/dev/nvme0n1", "username": "sen", "password": "matkhau-123"}
PHRASE = "CAI SENOS nvme0n1"


@pytest.fixture
def service(
    installer_runner: FakeRunner, live_source: Path, target: Path, tmp_path: Path
) -> InstallerService:
    return InstallerService(
        installer_runner,
        source=live_source,
        target=str(target),
        checks=lambda _disks: [Check("ok", "OK", "ok")],
        lock_path=tmp_path / "lock",
        log_path=tmp_path / "install.log",
    )


def wiped(service: InstallerService) -> bool:
    return bool(service.runner.ran("wipefs"))  # type: ignore[attr-defined]


def test_preview_describes_without_changing_anything(service: InstallerService) -> None:
    result = service.preview(DATA)
    assert result["errors"] == {} and result["phrase"] == PHRASE
    assert len(result["steps"]) == 11
    assert any("wipefs" in command for command in result["commands"])
    assert not any("matkhau-123" in command for command in result["commands"])
    assert [call[0] for call in service.runner.calls] == ["lsblk"]  # type: ignore[attr-defined]


def test_preview_reports_errors(service: InstallerService) -> None:
    assert "username" in service.preview({**DATA, "username": "ROOT"})["errors"]


def test_start_requires_a_preview(service: InstallerService) -> None:
    assert "disk" in service.start(DATA, PHRASE, background=False)
    assert not wiped(service)


@pytest.mark.parametrize("phrase", ["", "yes", PHRASE.lower(), PHRASE + " ", "CAI SENOS sda"])
def test_start_requires_the_exact_phrase(service: InstallerService, phrase: str) -> None:
    service.preview(DATA)
    assert "confirm" in service.start(DATA, phrase, background=False)
    assert not wiped(service)


def test_failed_check_blocks_installation(service: InstallerService) -> None:
    service._checks = lambda _disks: [Check("uefi", "UEFI", "fail", "Cần UEFI")]
    service.preview(DATA)
    assert "Cần UEFI" in service.start(DATA, PHRASE, background=False)["general"]
    assert not wiped(service)


def test_warnings_do_not_block(service: InstallerService) -> None:
    service._checks = lambda _disks: [Check("power", "Pin", "warn", "Pin yếu")]
    service.preview(DATA)
    assert service.start(DATA, PHRASE, background=False) == {}


def test_only_one_installer_at_a_time(service: InstallerService, tmp_path: Path) -> None:
    other = InstallerService(lock_path=tmp_path / "lock")
    assert other._acquire_lock()
    service.preview(DATA)
    assert "general" in service.start(DATA, PHRASE, background=False)
    assert not wiped(service)
    other._release_lock()


def test_full_run_in_background_then_reboot(service: InstallerService) -> None:
    service.preview(DATA)
    assert "general" in service.reboot()
    assert service.start(DATA, PHRASE) == {}
    service.wait()
    assert service.progress.phase == "done", service.progress.error
    assert "general" in service.start(DATA, PHRASE)  # never installs twice
    assert service.reboot() == {}
    assert service.runner.calls[-1] == ("systemctl", "reboot")  # type: ignore[attr-defined]


def test_failed_run_can_be_retried(service: InstallerService) -> None:
    service.runner.fail = ["pacstrap"]  # type: ignore[attr-defined]
    service.preview(DATA)
    assert service.start(DATA, PHRASE, background=False) == {}
    assert service.progress.phase == "failed"
    service.runner.fail = []  # type: ignore[attr-defined]
    assert service.start(DATA, PHRASE, background=False) == {}
    assert service.progress.phase == "done", service.progress.error


def test_demo_never_runs_commands(tmp_path: Path) -> None:
    runner = FakeRunner()
    service = InstallerService(runner, demo=True, demo_delay=0, source=tmp_path)
    assert service.state()["demo"] is True
    service.preview(DATA)
    assert service.start(DATA, PHRASE, background=False) == {}
    assert service.progress.phase == "done"
    assert service.reboot() == {}
    assert runner.calls == []


def test_state_lists_disks_checks_and_options(service: InstallerService) -> None:
    state = service.state()
    assert [disk["name"] for disk in state["disks"]] == ["nvme0n1", "sdb"]
    assert "Asia/Ho_Chi_Minh" in state["options"]["timezones"]
    assert state["phase"] == "idle"


def test_nvidia_with_android_warns(service: InstallerService) -> None:
    assert any("NVIDIA" in w for w in service.preview({**DATA, "nvidia": True})["warnings"])
