#!/usr/bin/env python3
"""Turn archiso's ``releng`` profile into the SenOS profile.

SenOS does not fork releng. It copies the version shipped by the installed
``archiso`` package, so boot loader and live-system fixes arrive for free, and
then adds its own layers on top:

* ``rootfs/common``     files used by both the USB system and installed machines
* ``rootfs/live``       files only for the USB system
* ``rootfs/installed``  files the installer copies onto the target machine
* ``packages/*.list``   package selections

This script only reads and writes ordinary files, so it needs neither Arch nor
root and is covered by the tests. ``build-iso.sh`` runs it before ``mkarchiso``.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MARKER = ".senos-profile"
LIVE_GROUPS = ("desktop", "hardware", "apps", "android", "live")
SKIPPED_NAMES = ("__pycache__", ".DS_Store", "Thumbs.db")

# Units that releng enables and SenOS replaces with NetworkManager, or that have
# no place on a desktop (a USB stick with a known password must not run sshd).
DISABLED_UNITS = ("iwd.service", "sshd.service")
DISABLED_PREFIXES = ("systemd-networkd",)
DISABLED_PATHS = ("dbus-org.freedesktop.network1.service", "cloud-init.target.wants")
ENABLED_UNITS = {
    "multi-user.target.wants/NetworkManager.service": (
        "/usr/lib/systemd/system/NetworkManager.service"
    ),
    "multi-user.target.wants/bluetooth.service": "/usr/lib/systemd/system/bluetooth.service",
    "dbus-org.bluez.service": "/usr/lib/systemd/system/bluetooth.service",
    "multi-user.target.wants/senos-live-setup.service": (
        "/etc/systemd/system/senos-live-setup.service"
    ),
}
BOOT_DIRECTORIES = ("efiboot", "grub", "syslinux")
BOOT_TITLES = (
    ("Arch Linux install medium", "SenOS"),
    ("MENU TITLE Arch Linux", "MENU TITLE SenOS"),
)


class ProfileError(Exception):
    pass


@dataclass(frozen=True)
class Permission:
    path: str  # absolute path inside the image
    uid: int
    gid: int
    mode: str  # octal, for example "755"


def parse_permissions(text: str) -> list[Permission]:
    result = []
    for number, line in enumerate(text.splitlines(), 1):
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        try:
            path, owner, mode = line.split()
            uid, gid = (int(part) for part in owner.split(":"))
            int(mode, 8)
        except ValueError as exc:
            raise ProfileError(f"permissions.list dòng {number} sai định dạng: {line}") from exc
        if not path.startswith("/") or ".." in path.split("/"):
            raise ProfileError(f"permissions.list dòng {number}: đường dẫn không hợp lệ")
        result.append(Permission(path, uid, gid, mode))
    return result


def parse_package_list(text: str) -> list[str]:
    names = (line.split("#", 1)[0].strip() for line in text.splitlines())
    return [name for name in names if name]


def source_files(directory: Path) -> list[Path]:
    """All files below ``directory`` as relative paths, in a stable order."""
    if not directory.is_dir():
        raise ProfileError(f"Thiếu thư mục {directory}")
    found = []
    for path in sorted(directory.rglob("*")):
        relative = path.relative_to(directory)
        if any(part in SKIPPED_NAMES for part in relative.parts) or path.suffix == ".pyc":
            continue
        if path.is_symlink():
            raise ProfileError(f"Không dùng liên kết tượng trưng trong dự án: {path}")
        if path.is_file():
            found.append(relative)
    return found


def copy_file(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    # releng contains symlinks; never write through one.
    if destination.is_symlink() or destination.exists():
        destination.unlink()
    shutil.copyfile(source, destination)


def copy_tree(source: Path, destination: Path) -> list[Path]:
    files = source_files(source)
    for relative in files:
        copy_file(source / relative, destination / relative)
    return files


def prepare_output(out: Path) -> None:
    """Create ``out``, deleting only a directory this script made earlier."""
    if out.is_symlink() or (out.exists() and not out.is_dir()):
        raise ProfileError(f"{out} không phải thư mục")
    if out.is_dir() and any(out.iterdir()):
        if not (out / MARKER).is_file():
            raise ProfileError(f"{out} đã có dữ liệu không do SenOS tạo, không xóa")
        shutil.rmtree(out)
    out.parent.mkdir(parents=True, exist_ok=True)


def configure_units(system: Path) -> None:
    for wants in system.glob("*.wants"):
        for entry in wants.iterdir():
            if entry.name in DISABLED_UNITS or entry.name.startswith(DISABLED_PREFIXES):
                entry.unlink()
    for name in DISABLED_PATHS:
        path = system / name
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        elif path.is_symlink() or path.exists():
            path.unlink()
    for name, target in ENABLED_UNITS.items():
        link = system / name
        link.parent.mkdir(parents=True, exist_ok=True)
        if link.is_symlink() or link.exists():
            link.unlink()
        link.symlink_to(target)


def rebrand_boot_menus(out: Path) -> None:
    for directory in BOOT_DIRECTORIES:
        for path in (out / directory).rglob("*"):
            if path.is_symlink() or not path.is_file() or path.suffix not in (".cfg", ".conf"):
                continue
            data = path.read_bytes()
            changed = data
            for old, new in BOOT_TITLES:
                changed = changed.replace(old.encode(), new.encode())
            if changed != data:
                path.write_bytes(changed)


def merge_packages(base: list[str], extra: list[str]) -> list[str]:
    return list(dict.fromkeys([*base, *extra]))


def profile_overrides(version: str, permissions: list[Permission]) -> str:
    entries = "".join(
        f'  ["{item.path}"]="{item.uid}:{item.gid}:{item.mode}"\n' for item in permissions
    )
    label = "SENOS_" + "".join(c for c in version if c.isdigit())
    return (
        "\n# --- SenOS (thêm bởi scripts/assemble_profile.py) ---\n"
        'iso_name="senos"\n'
        f'iso_label="{label[:32]}"\n'
        'iso_publisher="SenOS"\n'
        'iso_application="SenOS Live and Installer"\n'
        f'iso_version="{version}"\n'
        f"file_permissions+=(\n{entries})\n"
    )


def assemble(releng: Path, out: Path, project: Path = ROOT) -> dict[str, int]:
    for needed in ("profiledef.sh", "packages.x86_64", "airootfs", "pacman.conf"):
        if not (releng / needed).exists():
            raise ProfileError(f"{releng} không phải profile archiso (thiếu {needed})")
    out = out.resolve()
    if out == releng.resolve() or out in (project.resolve(), *project.resolve().parents):
        raise ProfileError(f"Thư mục đầu ra không an toàn: {out}")

    rootfs = project / "rootfs"
    version = (project / "VERSION").read_text(encoding="utf-8").strip()
    permissions = parse_permissions((rootfs / "permissions.list").read_text(encoding="utf-8"))

    prepare_output(out)
    shutil.copytree(releng, out, symlinks=True)
    (out / MARKER).write_text("Thư mục này được tạo tự động.\n", encoding="utf-8")
    airootfs = out / "airootfs"

    common = copy_tree(rootfs / "common", airootfs)
    copy_tree(rootfs / "live", airootfs)
    code = copy_tree(project / "src" / "senos", airootfs / "usr/lib/senos/senos")
    installed = copy_tree(rootfs / "installed", airootfs / "usr/share/senos/installed")

    for item in permissions:
        if not (airootfs / item.path.lstrip("/")).exists():
            raise ProfileError(f"permissions.list trỏ tới tệp không tồn tại: {item.path}")
    modes = {item.path.lstrip("/"): item.mode for item in permissions}

    system = [path.as_posix() for path in common]
    system += [f"usr/lib/senos/senos/{path.as_posix()}" for path in code]
    manifest = {
        "version": version,
        "system": [{"path": path, "mode": modes.get(path, "644")} for path in system],
        "installed": [
            {"path": path.as_posix(), "mode": modes.get(path.as_posix(), "644")}
            for path in installed
        ],
    }
    (airootfs / "usr/share/senos/manifest.json").write_text(
        json.dumps(manifest, indent=1) + "\n", encoding="utf-8"
    )

    lists = project / "packages"
    for path in sorted(lists.glob("*.list")):
        copy_file(path, airootfs / "usr/share/senos/packages" / path.name)
    extra: list[str] = []
    for group in LIVE_GROUPS:
        extra += parse_package_list((lists / f"{group}.list").read_text(encoding="utf-8"))
    base = parse_package_list((out / "packages.x86_64").read_text(encoding="utf-8"))
    packages = merge_packages(base, extra)
    (out / "packages.x86_64").write_text("\n".join(packages) + "\n", encoding="utf-8")

    profiledef = out / "profiledef.sh"
    profiledef.write_text(
        profiledef.read_text(encoding="utf-8") + profile_overrides(version, permissions),
        encoding="utf-8",
    )
    configure_units(airootfs / "etc/systemd/system")
    rebrand_boot_menus(out)
    return {"system": len(system), "installed": len(installed), "packages": len(packages)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Dựng profile archiso của SenOS")
    parser.add_argument("--releng", type=Path, default=Path("/usr/share/archiso/configs/releng"))
    parser.add_argument("--out", type=Path, default=ROOT / "build" / "profile")
    args = parser.parse_args(argv)
    try:
        summary = assemble(args.releng, args.out)
    except (ProfileError, OSError) as exc:
        print(f"Lỗi: {exc}", file=sys.stderr)
        return 1
    print(
        f"Đã tạo {args.out}: {summary['system']} tệp hệ thống, "
        f"{summary['installed']} tệp cho máy cài, {summary['packages']} gói"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
