#!/usr/bin/env python3
"""Check the package lists against the real Arch repositories (run on Arch).

Fails when a listed package no longer exists, or when a file SenOS puts into the
ISO is also owned by a package, which would make ``mkarchiso`` stop with a file
conflict half an hour into the build.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from assemble_profile import LIVE_GROUPS, parse_package_list, source_files  # noqa: E402

RELENG = Path("/usr/share/archiso/configs/releng/packages.x86_64")


def pacman(*args: str) -> list[str]:
    result = subprocess.run(["pacman", *args], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        print(result.stderr, file=sys.stderr)
        raise SystemExit(f"pacman {args[0]} thất bại")
    return result.stdout.split()


def main() -> int:
    listed: dict[str, str] = {}
    for path in sorted((ROOT / "packages").glob("*.list")):
        for name in parse_package_list(path.read_text(encoding="utf-8")):
            listed.setdefault(name, path.name)

    known = set(pacman("-Slq"))
    unknown = sorted(name for name in listed if name not in known)
    for name in unknown:
        print(f"KHÔNG TỒN TẠI: {name} (trong {listed[name]})")
    if unknown:
        return 1
    print(f"{len(listed)} gói đều tồn tại trong kho Arch")

    live: list[str] = parse_package_list(RELENG.read_text(encoding="utf-8"))
    for group in LIVE_GROUPS:
        live += parse_package_list((ROOT / "packages" / f"{group}.list").read_text("utf-8"))
    # Everything pacstrap would put into the ISO, including dependencies.
    closure = set(pacman("-Qq"))
    closure.update(pacman("-Sp", "--noconfirm", "--print-format", "%n", *dict.fromkeys(live)))

    ours = set()
    for layer in ("common", "live"):
        ours.update(path.as_posix() for path in source_files(ROOT / "rootfs" / layer))
    # releng deliberately ships these paths itself.
    releng_files = {"etc/hostname", "etc/motd"}
    releng_files.add("etc/systemd/system/getty@tty1.service.d/autologin.conf")

    owned = set()
    names = sorted(closure & known)
    for start in range(0, len(names), 200):
        owned.update(pacman("-Flq", *names[start : start + 200]))
    conflicts = sorted((ours & owned) - releng_files)
    for path in conflicts:
        print(f"TRÙNG TỆP với gói Arch: /{path}")
    if not conflicts:
        print(f"Không có tệp nào của SenOS trùng với {len(names)} gói")
    return 1 if conflicts else 0


if __name__ == "__main__":
    sys.exit(main())
