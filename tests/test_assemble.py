"""Assemble the ISO profile from a miniature copy of archiso's releng."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import assemble_profile
import pytest
from assemble_profile import ProfileError, assemble, parse_permissions

from fakes import FakeRunner, write
from senos.installer.actions import Context, CopySystemFiles
from senos.installer.plan import read_packages

ROOT = Path(__file__).resolve().parents[1]

PROFILEDEF = """#!/usr/bin/env bash
iso_name="archlinux"
iso_label="ARCH_209901"
file_permissions=(
  ["/etc/shadow"]="0:0:400"
)
"""


def link(path: Path, target: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.symlink_to(target)


def fake_releng(path: Path) -> Path:
    write(path / "profiledef.sh", PROFILEDEF)
    write(path / "packages.x86_64", "base\nlinux\nopenssh\nsudo\n")
    write(path / "pacman.conf", "[options]\n")
    write(path / "airootfs/etc/hostname", "archiso\n")
    write(path / "airootfs/etc/motd", "arch\n")
    write(path / "airootfs/etc/shadow", "root::::::\n")
    link(path / "airootfs/etc/resolv.conf", "/run/systemd/resolve/stub-resolv.conf")
    system = path / "airootfs/etc/systemd/system"
    for unit in (
        "multi-user.target.wants/iwd.service",
        "multi-user.target.wants/sshd.service",
        "multi-user.target.wants/systemd-networkd.service",
        "multi-user.target.wants/systemd-resolved.service",
        "multi-user.target.wants/pacman-init.service",
        "sockets.target.wants/systemd-networkd.socket",
        "network-online.target.wants/systemd-networkd-wait-online.service",
        "cloud-init.target.wants/cloud-init.service",
        "dbus-org.freedesktop.network1.service",
    ):
        link(system / unit, "/usr/lib/systemd/system/" + unit.rsplit("/", 1)[-1])
    write(
        system / "getty@tty1.service.d/autologin.conf",
        "[Service]\nExecStart=-/sbin/agetty --autologin root\n",
    )
    write(path / "efiboot/loader/entries/01.conf", "title    Arch Linux install medium (x86_64)\n")
    write(path / "syslinux/head.cfg", "MENU TITLE Arch Linux\n")
    return path


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> Path:
    base = tmp_path_factory.mktemp("iso")
    out = base / "profile"
    assemble(fake_releng(base / "releng"), out)
    return out


def profile_values(profile: Path) -> dict[str, str]:
    script = (
        'declare -A file_permissions=(); source "$1"; '
        'printf "name=%s\\nlabel=%s\\nversion=%s\\n" "$iso_name" "$iso_label" "$iso_version"; '
        'for k in "${!file_permissions[@]}"; '
        'do printf "%s=%s\\n" "$k" "${file_permissions[$k]}"; done'
    )
    output = subprocess.run(
        ["bash", "-euc", script, "-", str(profile / "profiledef.sh")],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return dict(line.split("=", 1) for line in output.splitlines())


def test_profiledef_keeps_releng_and_adds_senos(built: Path) -> None:
    values = profile_values(built)
    version = (ROOT / "VERSION").read_text().strip()
    assert values["name"] == "senos" and values["version"] == version
    assert len(values["label"]) <= 32 and values["label"].startswith("SENOS_")
    assert values["/etc/shadow"] == "0:0:400"
    assert values["/usr/bin/senos-install"] == "0:0:755"
    assert values["/etc/sudoers.d/10-senos-live"] == "0:0:440"


def test_packages_are_merged_once(built: Path) -> None:
    packages = (built / "packages.x86_64").read_text().split()
    assert packages[:4] == ["base", "linux", "openssh", "sudo"]
    assert len(packages) == len(set(packages))
    assert {"hyprland", "chromium", "waydroid", "arch-install-scripts", "python"} <= set(packages)
    # The USB boots archiso's stock kernel; NVIDIA modules are for installed machines.
    assert not {"linux-zen", "nvidia-open-dkms"} & set(packages)


def test_layers_land_in_the_right_places(built: Path) -> None:
    root = built / "airootfs"
    assert (root / "usr/lib/senos/senos/installer/cli.py").is_file()
    assert (root / "usr/lib/senos/senos/installer/static/index.html").is_file()
    assert (root / "usr/lib/senos/senos/webui/static/lotus.svg").is_file()
    assert (root / "usr/share/senos/installed/etc/greetd/config.toml").is_file()
    assert not (root / "etc/greetd").exists()
    assert (root / "etc/hostname").read_text() == "senos-live\n"
    assert (
        "--autologin sen"
        in (root / "etc/systemd/system/getty@tty1.service.d/autologin.conf").read_text()
    )
    assert (root / "etc/resolv.conf").is_symlink()
    assert not list(root.rglob("__pycache__"))


def test_systemd_units(built: Path) -> None:
    system = built / "airootfs/etc/systemd/system"
    present = {
        path.relative_to(system).as_posix() for path in system.rglob("*") if path.is_symlink()
    }
    assert {
        "multi-user.target.wants/NetworkManager.service",
        "multi-user.target.wants/bluetooth.service",
        "multi-user.target.wants/senos-live-setup.service",
        "multi-user.target.wants/systemd-resolved.service",
        "multi-user.target.wants/pacman-init.service",
        "dbus-org.bluez.service",
    } == present


def test_boot_menus_are_rebranded(built: Path) -> None:
    assert "SenOS (x86_64)" in (built / "efiboot/loader/entries/01.conf").read_text()
    assert (built / "syslinux/head.cfg").read_text() == "MENU TITLE SenOS\n"


def test_installer_can_install_from_the_assembled_image(built: Path, tmp_path: Path) -> None:
    """The manifest written here is exactly what the installer reads."""
    source = built / "airootfs"
    CopySystemFiles().execute(Context(FakeRunner(), tmp_path, source), lambda _line: None)
    manifest = json.loads((source / "usr/share/senos/manifest.json").read_text())
    for entry in manifest["system"] + manifest["installed"]:
        copied = tmp_path / entry["path"]
        assert copied.is_file(), entry["path"]
        assert stat.S_IMODE(copied.stat().st_mode) == int(entry["mode"], 8)
    paths = {entry["path"] for entry in manifest["system"]}
    assert {"usr/bin/senos-install", "etc/skel/.config/hypr/hyprland.lua"} <= paths
    assert not any("senos-live" in path or "installer.desktop" in path for path in paths)
    assert os.access(tmp_path / "usr/lib/senos/system-apply", os.X_OK)
    packages = read_packages(source / "usr/share/senos/packages", android=True, nvidia=True)
    assert "linux-zen" in packages


@pytest.mark.parametrize(
    ("command", "arguments"),
    [
        ("senos-install", ["--demo", "list-disks"]),
        ("senos-pkg", ["--version"]),
        ("senos-android", ["--help"]),
        ("senos-mode", ["--help"]),
        ("senos-optimize", ["--help"]),
    ],
)
def test_launchers_run_from_the_assembled_tree(
    built: Path, command: str, arguments: list[str]
) -> None:
    root = built / "airootfs"
    code = (root / "usr/bin" / command).read_text(encoding="utf-8")
    assert code.startswith("#!/usr/bin/python3 -I\n")
    code = code.replace('"/usr/lib/senos"', repr(str(root / "usr/lib/senos")))
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-c", code, *arguments],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_rebuilding_replaces_only_our_own_output(tmp_path: Path) -> None:
    releng = fake_releng(tmp_path / "releng")
    out = tmp_path / "out"
    assemble(releng, out)
    write(out / "stale", "x")
    assemble(releng, out)
    assert not (out / "stale").exists()
    foreign = write(tmp_path / "documents/important.txt", "keep").parent
    with pytest.raises(ProfileError, match="không do SenOS"):
        assemble(releng, foreign)
    assert (foreign / "important.txt").read_text() == "keep"


@pytest.mark.parametrize("target", [ROOT, ROOT.parent, Path("/")])
def test_dangerous_output_directories_are_refused(tmp_path: Path, target: Path) -> None:
    with pytest.raises(ProfileError):
        assemble(fake_releng(tmp_path / "releng"), target)


def test_releng_itself_is_never_overwritten(tmp_path: Path) -> None:
    releng = fake_releng(tmp_path / "releng")
    with pytest.raises(ProfileError):
        assemble(releng, releng)
    assert (releng / "profiledef.sh").is_file()


def test_missing_releng(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = assemble_profile.main(["--releng", str(tmp_path), "--out", str(tmp_path / "o")])
    assert code == 1 and "không phải profile archiso" in capsys.readouterr().err


@pytest.mark.parametrize(
    "line", ["/a 0:0", "a 0:0 755", "/a/../b 0:0 755", "/a root 755", "/a 0:0 rwx"]
)
def test_bad_permission_lines(line: str) -> None:
    with pytest.raises(ProfileError):
        parse_permissions(line)


# -- build-iso.sh -------------------------------------------------------------


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    destination = tmp_path / "repo"
    ignore = shutil.ignore_patterns("build", "out", ".git", "__pycache__", ".*cache")
    shutil.copytree(ROOT, destination, ignore=ignore)
    fake_releng(tmp_path / "releng")
    mkarchiso = write(
        tmp_path / "bin/mkarchiso",
        "#!/bin/bash\nset -e\n"
        "while [[ $# -gt 1 ]]; do case $1 in -o) out=$2; shift;; -w) shift;; esac; shift; done\n"
        'source <(grep -E "^iso_version=" "$1/profiledef.sh")\n'
        'echo iso >"$out/senos-$iso_version-x86_64.iso"\n',
    )
    mkarchiso.chmod(0o755)
    return destination


def build(checkout: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    base = checkout.parent
    environment = {**os.environ, "PATH": f"{base / 'bin'}:{os.environ['PATH']}"}
    return subprocess.run(
        # Through bash: a checkout uploaded from Windows has lost its executable bits.
        [
            "bash",
            str(checkout / "scripts/build-iso.sh"),
            "--releng",
            str(base / "releng"),
            *arguments,
        ],
        capture_output=True,
        text=True,
        env=environment,
        check=False,
    )


def test_build_script_prepare_only(checkout: Path) -> None:
    result = build(checkout, "--prepare-only")
    assert result.returncode == 0, result.stderr
    assert (checkout / "build/profile/profiledef.sh").is_file()


@pytest.mark.parametrize("arguments", [["--nope"], ["--work"]])
def test_build_script_rejects_bad_options(checkout: Path, arguments: list[str]) -> None:
    assert build(checkout, *arguments).returncode != 0


@pytest.mark.skipif(os.geteuid() != 0, reason="the full script insists on root")
def test_build_script_produces_checksum_and_protects_data(checkout: Path) -> None:
    base = checkout.parent
    result = build(checkout, "--work", str(base / "work"), "--out", str(base / "iso"))
    assert result.returncode == 0, result.stderr
    version = (ROOT / "VERSION").read_text().strip()
    checksum = base / "iso" / f"senos-{version}-x86_64.iso.sha256"
    assert checksum.read_text().endswith(f"  senos-{version}-x86_64.iso\n")
    precious = write(base / "precious/data", "keep")
    refused = build(checkout, "--work", str(precious.parent), "--out", str(base / "iso"))
    assert refused.returncode != 0 and precious.read_text() == "keep"
