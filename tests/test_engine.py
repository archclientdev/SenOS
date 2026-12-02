"""Whole installations against a fake system: everything except real disks."""

from __future__ import annotations

from pathlib import Path

import pytest

from fakes import FakeRunner
from senos.installer.actions import Context
from senos.installer.config import InstallConfig
from senos.installer.disks import list_disks
from senos.installer.engine import MAX_LOG_LINES, Engine, Progress
from senos.installer.plan import PlanOptions, build_plan, read_packages

SECRET = "mat-khau-sieu-bi-mat"
DESTRUCTIVE = ("wipefs", "sfdisk", "mkfs.fat", "mkfs.ext4", "mkfs.btrfs", "pacstrap")


def run_install(
    runner: FakeRunner, target: Path, source: Path, log: Path, **changes: object
) -> tuple[bool, Progress]:
    disk = next(d for d in list_disks(runner) if d.name == "nvme0n1")
    config = InstallConfig.from_dict(
        {"disk": disk.path, "username": "sen", "password": SECRET, "full_name": "Sen", **changes}
    )
    packages = read_packages(
        source / "usr/share/senos/packages", android=config.android, nvidia=config.nvidia
    )
    steps = build_plan(config, disk, PlanOptions(packages, str(target), log_path=str(log)))
    progress = Progress()
    engine = Engine(
        steps,
        Context(runner, target, source),
        progress,
        log_path=log,
        secrets=(config.password,),
    )
    return engine.run(), progress


@pytest.mark.parametrize("filesystem", ["ext4", "btrfs"])
def test_successful_installation(
    installer_runner: FakeRunner,
    target: Path,
    live_source: Path,
    tmp_path: Path,
    filesystem: str,
) -> None:
    log = tmp_path / "install.log"
    ok, progress = run_install(
        installer_runner, target, live_source, log, filesystem=filesystem, nvidia=True
    )
    snapshot = progress.snapshot()
    assert ok, snapshot["error"]
    assert snapshot["percent"] == 100 and snapshot["phase"] == "done"
    assert {step["status"] for step in snapshot["steps"]} == {"done"}

    def read(path: str) -> str:
        return (target / path).read_text(encoding="utf-8")

    assert read("etc/hostname") == "senos\n"
    assert read("etc/locale.conf") == "LANG=vi_VN.UTF-8\n"
    assert read("etc/vconsole.conf") == "KEYMAP=us\n"
    assert read("etc/senos/keyboard-layout") == "us\n"
    assert "vi_VN.UTF-8 UTF-8" in read("etc/locale.gen").splitlines()
    assert "swap" not in read("etc/fstab")
    assert "linux-zen" in read("boot/loader/entries/senos.conf")
    assert ("rootflags=subvol=@" in read("boot/loader/entries/senos.conf")) == (
        filesystem == "btrfs"
    )
    assert (target / "etc/greetd/config.toml").is_file()
    assert (target / "var/log/senos-install.log").is_file()

    (pacstrap,) = installer_runner.ran("pacstrap")
    assert pacstrap[:3] == ("pacstrap", "-K", str(target))
    assert {"linux-zen", "waydroid", "nvidia-open-dkms"} <= set(pacstrap)
    assert installer_runner.calls[-1] == ("umount", "-R", str(target))

    # The password reaches chpasswd on stdin and appears nowhere else.
    assert any(SECRET in text for text in installer_runner.inputs.values())
    assert all(SECRET not in " ".join(call) for call in installer_runner.calls)
    assert SECRET not in log.read_text(encoding="utf-8")
    assert SECRET not in "\n".join(snapshot["log"])


def test_nothing_is_erased_when_the_disk_changed(
    installer_runner: FakeRunner, target: Path, live_source: Path, tmp_path: Path
) -> None:
    disks = installer_runner.replies["lsblk"]
    assert isinstance(disks, str)
    answers = [disks, disks.replace("SERIAL-nvme0n1", "SWAPPED")]

    def lsblk(_argv, _input):
        from senos.common.runner import Result

        return Result(0, answers.pop(0) if len(answers) > 1 else answers[0])

    installer_runner.replies["lsblk"] = lsblk
    ok, progress = run_install(installer_runner, target, live_source, tmp_path / "log")
    assert not ok and "đã thay đổi" in progress.error
    assert not any(call[0] in DESTRUCTIVE for call in installer_runner.calls)


@pytest.mark.parametrize("program", ["sfdisk", "mkfs.fat", "pacstrap", "mkinitcpio", "bootctl"])
def test_failure_stops_and_unmounts(
    installer_runner: FakeRunner,
    target: Path,
    live_source: Path,
    tmp_path: Path,
    program: str,
) -> None:
    installer_runner.fail = [program]
    ok, progress = run_install(installer_runner, target, live_source, tmp_path / "log")
    snapshot = progress.snapshot()
    assert not ok and snapshot["phase"] == "failed" and snapshot["percent"] < 100
    assert [s["status"] for s in snapshot["steps"]].count("failed") == 1
    assert installer_runner.calls[-1] == ("umount", "-R", str(target))
    failed_at = next(
        i for i, c in enumerate(installer_runner.calls) if FakeRunner.matches(program, c)
    )
    assert not any(c[0] in DESTRUCTIVE for c in installer_runner.calls[failed_at + 1 :])


def test_firmware_boot_entry_is_requested(
    installer_runner: FakeRunner, target: Path, live_source: Path, tmp_path: Path
) -> None:
    assert run_install(installer_runner, target, live_source, tmp_path / "log")[0]
    (bootctl,) = [c for c in installer_runner.ran("arch-chroot") if "bootctl" in c]
    assert "--variables=yes" in bootctl and bootctl[-1] == "install"


def test_optional_steps_may_fail(
    installer_runner: FakeRunner, target: Path, live_source: Path, tmp_path: Path
) -> None:
    installer_runner.fail = ["reflector", "timedatectl", "hwclock"]
    ok, progress = run_install(installer_runner, target, live_source, tmp_path / "log")
    assert ok, progress.error
    assert any("Bỏ qua bước phụ" in line for line in progress.snapshot()["log"])


def test_secrets_are_redacted_from_error_messages(
    installer_runner: FakeRunner, target: Path, live_source: Path, tmp_path: Path
) -> None:
    from senos.common.runner import CommandError

    def leaky(argv, _input):
        # Only the password step fails; every other chroot command succeeds.
        if "chpasswd" in argv:
            raise CommandError(argv, 1, f"bad entry sen:{SECRET}")
        from senos.common.runner import Result

        return Result(0)

    installer_runner.replies["arch-chroot"] = leaky
    ok, progress = run_install(installer_runner, target, live_source, tmp_path / "log")
    assert not ok and SECRET not in progress.error and "********" in progress.error


def test_dry_run_touches_nothing(target: Path, live_source: Path) -> None:
    runner = FakeRunner()
    config = InstallConfig.from_dict({"disk": "/dev/nvme0n1", "username": "a", "password": "b" * 6})
    from senos.installer.disks import demo_disks

    steps = build_plan(config, demo_disks()[0], PlanOptions(("base",), str(target)))
    progress = Progress()
    assert Engine(steps, Context(runner, target, live_source), progress, dry_run=True).run()
    assert runner.calls == [] and list(target.iterdir()) == []


def test_log_is_bounded_and_resumable() -> None:
    progress = Progress()
    for number in range(MAX_LOG_LINES + 10):
        progress.log(str(number))
    snapshot = progress.snapshot()
    assert len(snapshot["log"]) == MAX_LOG_LINES and snapshot["log"][0] == "10"
    assert snapshot["next"] == MAX_LOG_LINES + 10
    assert progress.snapshot(snapshot["next"] - 2)["log"] == [
        str(MAX_LOG_LINES + 8),
        str(MAX_LOG_LINES + 9),
    ]
    assert progress.snapshot(snapshot["next"])["log"] == []
