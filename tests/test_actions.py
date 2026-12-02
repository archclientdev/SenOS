from __future__ import annotations

import json
import stat
from pathlib import Path

import pytest

from fakes import FakeRunner, lsblk, node, write
from senos.installer.actions import (
    AppendFstab,
    Command,
    Context,
    CopyInstallLog,
    CopyNetworkProfiles,
    CopySystemFiles,
    EnableLocales,
    InstallError,
    VerifyBootLoader,
    VerifyDisk,
    WriteBootEntry,
    WriteFile,
    boot_entry,
    enable_locales,
    filter_fstab,
    inside,
)


def ignore(_line: str) -> None:
    pass


def mode_of(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


@pytest.fixture
def ctx(target: Path, live_source: Path) -> Context:
    return Context(FakeRunner(), target, live_source)


@pytest.mark.parametrize("path", ["/etc/passwd", "../outside", "etc/../../outside"])
def test_inside_refuses_escaping_paths(target: Path, path: str) -> None:
    with pytest.raises(InstallError):
        inside(target, path)


def test_inside_refuses_directory_symlink_that_leaves_target(target: Path, tmp_path: Path) -> None:
    outside = tmp_path / "host-etc"
    outside.mkdir()
    (target / "etc").symlink_to(outside)
    with pytest.raises(InstallError, match="thoát khỏi"):
        inside(target, "etc/hostname")


def test_write_file_replaces_a_symlink_instead_of_following_it(
    ctx: Context, tmp_path: Path
) -> None:
    victim = write(tmp_path / "victim", "untouched")
    (ctx.target / "etc").mkdir()
    (ctx.target / "etc/hostname").symlink_to(victim)
    WriteFile("etc/hostname", "may\n").execute(ctx, ignore)
    assert victim.read_text() == "untouched"
    assert (ctx.target / "etc/hostname").read_text() == "may\n"


def test_write_file_applies_mode(ctx: Context) -> None:
    WriteFile("etc/sudoers.d/10-wheel", "x\n", mode=0o440).execute(ctx, ignore)
    assert mode_of(ctx.target / "etc/sudoers.d/10-wheel") == 0o440


def test_secret_command_hides_input() -> None:
    action = Command(("chpasswd",), input_text="sen:bi-mat\n", secret=True)
    assert "bi-mat" not in action.describe() and "bi-mat" not in repr(action)
    runner = FakeRunner()
    action.execute(Context(runner, Path("/t")), ignore)
    assert runner.inputs[("chpasswd",)] == "sen:bi-mat\n"


def identity_of(device: dict) -> tuple[str, int, str]:
    return (device["path"], device["size"], device["serial"])


def test_verify_disk_accepts_the_same_free_disk(target: Path) -> None:
    device = node("sda")
    runner = FakeRunner({"lsblk": lsblk(device)})
    VerifyDisk(identity_of(device)).execute(Context(runner, target), ignore)


@pytest.mark.parametrize(
    "now",
    [
        node("sda", serial="ANOTHER"),  # a different drive took the name
        node("sdb"),  # the drive was unplugged
        node("sda", mountpoints=["/mnt"]),  # somebody started using it
    ],
)
def test_verify_disk_stops_when_anything_changed(target: Path, now: dict) -> None:
    runner = FakeRunner({"lsblk": lsblk(now)})
    with pytest.raises(InstallError):
        VerifyDisk(identity_of(node("sda"))).execute(Context(runner, target), ignore)


def test_filter_fstab_removes_swap_only() -> None:
    text = (
        "# a\nUUID=1 / ext4 rw 0 1\n\n# s\n/dev/sda3 none swap defaults 0 0\n\n"
        "# b\nUUID=2 /boot vfat rw 0 2\n"
    )
    result = filter_fstab(text)
    assert "swap" not in result and "/boot" in result and "UUID=1 /" in result


def test_append_fstab_requires_root_and_boot(ctx: Context) -> None:
    ctx.runner = FakeRunner({"genfstab": "UUID=1 / ext4 rw 0 1\n"})
    with pytest.raises(InstallError, match="fstab"):
        AppendFstab().execute(ctx, ignore)


def test_append_fstab_keeps_existing_lines(ctx: Context) -> None:
    write(ctx.target / "etc/fstab", "# header\n")
    ctx.runner = FakeRunner({"genfstab": "UUID=1 / ext4 rw 0 1\n\nUUID=2 /boot vfat rw 0 2\n"})
    AppendFstab().execute(ctx, ignore)
    text = (ctx.target / "etc/fstab").read_text()
    assert text.startswith("# header\n") and "UUID=2 /boot" in text


def test_enable_locales() -> None:
    text = "#en_US.UTF-8 UTF-8  \n#vi_VN UTF-8\n#vi_VN.UTF-8 UTF-8\n"
    result = enable_locales(text, ["en_US.UTF-8", "vi_VN.UTF-8", "ko_KR.UTF-8", "en_US.UTF-8"])
    lines = result.splitlines()
    assert lines == ["en_US.UTF-8 UTF-8", "#vi_VN UTF-8", "vi_VN.UTF-8 UTF-8", "ko_KR.UTF-8 UTF-8"]


def test_enable_locales_creates_the_file(ctx: Context) -> None:
    EnableLocales(("vi_VN.UTF-8",)).execute(ctx, ignore)
    assert (ctx.target / "etc/locale.gen").read_text() == "vi_VN.UTF-8 UTF-8\n"


def test_copy_system_files_applies_manifest(ctx: Context) -> None:
    lines: list[str] = []
    CopySystemFiles().execute(ctx, lines.append)
    assert mode_of(ctx.target / "usr/bin/senos-tool") == 0o755
    assert mode_of(ctx.target / "etc/xdg/example.conf") == 0o644
    assert (ctx.target / "etc/greetd/config.toml").is_file()
    assert lines == ["Đã chép 3 tệp"]


@pytest.mark.parametrize(
    "manifest",
    ["not json", "{}", json.dumps({"system": [], "installed": None})],
)
def test_copy_system_files_rejects_a_bad_manifest(ctx: Context, manifest: str) -> None:
    write(ctx.source / "usr/share/senos/manifest.json", manifest)
    with pytest.raises(InstallError):
        CopySystemFiles().execute(ctx, ignore)


def test_copy_system_files_refuses_traversal(ctx: Context) -> None:
    manifest = {"system": [{"path": "../../etc/shadow", "mode": "644"}], "installed": []}
    write(ctx.source / "usr/share/senos/manifest.json", json.dumps(manifest))
    with pytest.raises(InstallError):
        CopySystemFiles().execute(ctx, ignore)


def test_copy_system_files_reports_a_missing_file(ctx: Context) -> None:
    (ctx.source / "usr/bin/senos-tool").unlink()
    with pytest.raises(InstallError, match="Thiếu tệp"):
        CopySystemFiles().execute(ctx, ignore)


def test_boot_entry_options() -> None:
    assert "root=UUID=abcd rw" in boot_entry("abcd", "ext4")
    assert "rootflags=subvol=@" not in boot_entry("abcd", "ext4")
    assert "rootflags=subvol=@" in boot_entry("abcd", "btrfs")


def test_boot_entry_needs_a_kernel_and_a_uuid(ctx: Context) -> None:
    action = WriteBootEntry("/dev/sda2", "ext4")
    with pytest.raises(InstallError, match="vmlinuz"):
        action.execute(ctx, ignore)
    write(ctx.target / "boot/vmlinuz-linux-zen")
    write(ctx.target / "boot/initramfs-linux-zen.img")
    ctx.runner = FakeRunner({"blkid": "\n"})
    with pytest.raises(InstallError, match="UUID"):
        action.execute(ctx, ignore)
    ctx.runner = FakeRunner({"blkid": "1234-abcd\n"})
    action.execute(ctx, ignore)
    assert "UUID=1234-abcd" in (ctx.target / "boot/loader/entries/senos.conf").read_text()


def test_boot_loader_files_are_verified(ctx: Context) -> None:
    with pytest.raises(InstallError, match="khởi động"):
        VerifyBootLoader().execute(ctx, ignore)
    write(ctx.target / "boot/EFI/systemd/systemd-bootx64.efi")
    with pytest.raises(InstallError, match="BOOTX64"):
        VerifyBootLoader().execute(ctx, ignore)
    write(ctx.target / "boot/EFI/BOOT/BOOTX64.EFI")
    VerifyBootLoader().execute(ctx, ignore)


def test_network_profiles_are_copied_privately(ctx: Context) -> None:
    CopyNetworkProfiles().execute(ctx, ignore)
    copied = ctx.target / "etc/NetworkManager/system-connections/nha.nmconnection"
    assert mode_of(copied) == 0o600


def test_install_log_is_copied_privately(ctx: Context, tmp_path: Path) -> None:
    log = write(tmp_path / "install.log", "ok\n")
    CopyInstallLog(str(log)).execute(ctx, ignore)
    assert mode_of(ctx.target / "var/log/senos-install.log") == 0o600
    CopyInstallLog(str(tmp_path / "missing")).execute(ctx, ignore)
