"""Read what an Android package contains without installing it.

Packages are untrusted downloads. Archive member names are never used as paths
on disk, sizes are limited, and identifiers that later reach ``adb`` are
validated against strict patterns.
"""

from __future__ import annotations

import json
import re
import shutil
import tempfile
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from senos.pkg import axml

GIB = 1024**3
MAX_MANIFEST = 16 * 1024 * 1024
MAX_METADATA = 2 * 1024 * 1024
MAX_ICON = 2 * 1024 * 1024
MAX_TOTAL = 16 * GIB
MAX_APKS = 500
# The default Waydroid image is based on Android 13.
WAYDROID_SDK = 33

PACKAGE_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+")
OBB_NAME = re.compile(r"(main|patch)\.\d+\.([A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)+)\.obb")
ABI_BY_SPLIT = {
    "arm64_v8a": "arm64-v8a",
    "armeabi_v7a": "armeabi-v7a",
    "armeabi": "armeabi",
    "x86": "x86",
    "x86_64": "x86_64",
}
# Preference of a Waydroid x86_64 system; ARM entries need a translation layer.
ABI_ORDER = ("x86_64", "x86", "arm64-v8a", "armeabi-v7a", "armeabi")


class PackageError(ValueError):
    """The file cannot be installed. The message is meant for the user."""


@dataclass(frozen=True)
class ApkEntry:
    member: str  # empty for a plain .apk file
    split: str  # empty for the base APK
    abi: str
    size: int


@dataclass(frozen=True)
class ObbEntry:
    member: str
    filename: str
    size: int


@dataclass(frozen=True)
class PackageInfo:
    path: Path
    kind: str
    package: str
    label: str
    version_name: str
    version_code: int | None
    min_sdk: int | None
    target_sdk: int | None
    permissions: tuple[str, ...]
    abis: tuple[str, ...]
    apks: tuple[ApkEntry, ...]
    obbs: tuple[ObbEntry, ...] = ()
    icon: bytes | None = field(default=None, repr=False)

    @property
    def install_size(self) -> int:
        return sum(a.size for a in select_apks(self)) + sum(o.size for o in self.obbs)


@dataclass(frozen=True)
class _Apk:
    package: str
    split: str
    version_name: str
    version_code: int | None
    min_sdk: int | None
    target_sdk: int | None
    permissions: tuple[str, ...]
    abis: tuple[str, ...]


def _integer(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return None


def _read_member(archive: zipfile.ZipFile, name: str, limit: int) -> bytes:
    info = archive.getinfo(name)
    if info.file_size > limit:
        raise PackageError(f"{name} trong gói lớn bất thường")
    with archive.open(info) as handle:
        return handle.read(limit + 1)


def _open_zip(source: Path) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(source)
    except (zipfile.BadZipFile, OSError) as exc:
        raise PackageError("Tệp bị hỏng hoặc không phải gói Android") from exc


def _inspect_apk(source: Path) -> _Apk:
    with _open_zip(source) as archive:
        if "AndroidManifest.xml" not in archive.namelist():
            raise PackageError("APK không có AndroidManifest.xml")
        try:
            elements = axml.parse(_read_member(archive, "AndroidManifest.xml", MAX_MANIFEST))
        except axml.AxmlError as exc:
            raise PackageError(f"Không đọc được manifest: {exc}") from exc
        abis = {
            parts[1]
            for parts in (name.split("/") for name in archive.namelist())
            if len(parts) == 3 and parts[0] == "lib" and parts[2].endswith(".so")
        }
    manifest = next((e for e in elements if e.tag == "manifest"), None)
    if manifest is None:
        raise PackageError("Manifest không hợp lệ")
    package = str(manifest.attributes.get("package", ""))
    if not PACKAGE_NAME.fullmatch(package):
        raise PackageError("Tên gói ứng dụng không hợp lệ")
    sdk = next((e.attributes for e in elements if e.tag == "uses-sdk"), {})
    permissions = dict.fromkeys(
        str(e.attributes["name"])
        for e in elements
        if e.tag == "uses-permission" and "name" in e.attributes
    )
    version_name = manifest.attributes.get("versionName", "")
    if isinstance(version_name, str) and version_name.startswith("@0x"):
        version_name = ""
    return _Apk(
        package=package,
        split=str(manifest.attributes.get("split", "")),
        version_name=str(version_name),
        version_code=_integer(manifest.attributes.get("versionCode")),
        min_sdk=_integer(sdk.get("minSdkVersion")),
        target_sdk=_integer(sdk.get("targetSdkVersion")),
        permissions=tuple(permissions),
        abis=tuple(sorted(abis)),
    )


def split_abi(split: str) -> str:
    """Return the ABI a configuration split targets, or an empty string."""
    return ABI_BY_SPLIT.get(split.rsplit(".", 1)[-1], "") if split else ""


def select_apks(info: PackageInfo, order: Sequence[str] = ABI_ORDER) -> list[ApkEntry]:
    """Pick the APKs to install: every split except those for unused CPU types."""
    available = {entry.abi for entry in info.apks if entry.abi}
    chosen = next((abi for abi in order if abi in available), "")
    selected = [entry for entry in info.apks if not entry.abi or entry.abi == chosen]
    return sorted(selected, key=lambda entry: (entry.split != "", entry.split))


def warnings_for(info: PackageInfo) -> list[str]:
    warnings: list[str] = []
    if info.abis and not {"x86", "x86_64"} & set(info.abis):
        warnings.append(
            "Ứng dụng chỉ có mã cho chip ARM. Máy x86 cần lớp dịch ARM "
            "(libndk hoặc libhoudini) mới chạy được."
        )
    if info.min_sdk is not None and info.min_sdk > WAYDROID_SDK:
        warnings.append(
            f"Cần Android API {info.min_sdk}, cao hơn Android 13 (API {WAYDROID_SDK}) mặc định."
        )
    return warnings


def _metadata(archive: zipfile.ZipFile, name: str) -> dict[str, Any]:
    if name not in archive.namelist():
        return {}
    try:
        data = json.loads(_read_member(archive, name, MAX_METADATA).decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _icon(archive: zipfile.ZipFile) -> bytes | None:
    if "icon.png" not in archive.namelist():
        return None
    if archive.getinfo("icon.png").file_size > MAX_ICON:
        return None
    data = archive.read("icon.png")
    return data if data.startswith(b"\x89PNG\r\n\x1a\n") else None


def extract_member(archive: zipfile.ZipFile, member: str, destination: Path) -> None:
    """Copy one member to a path chosen by the caller (never by the archive)."""
    try:
        with archive.open(member) as source, destination.open("xb") as target:
            shutil.copyfileobj(source, target, 1024 * 1024)
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError) as exc:
        # RuntimeError: encrypted member; NotImplementedError: unknown compression.
        raise PackageError(f"Không giải nén được {member}: tệp hỏng hoặc bị mã hóa") from exc


def _single(path: Path) -> PackageInfo:
    apk = _inspect_apk(path)
    if apk.split:
        raise PackageError("Đây chỉ là một phần (split) của ứng dụng, cần tệp XAPK hoặc APKS")
    return PackageInfo(
        path=path,
        kind="apk",
        package=apk.package,
        label=apk.package,
        version_name=apk.version_name,
        version_code=apk.version_code,
        min_sdk=apk.min_sdk,
        target_sdk=apk.target_sdk,
        permissions=apk.permissions,
        abis=apk.abis,
        apks=(ApkEntry("", "", "", path.stat().st_size),),
    )


def _bundle(path: Path, archive: zipfile.ZipFile, workdir: Path) -> PackageInfo:
    names = [n for n in archive.namelist() if not n.startswith("__MACOSX/")]
    members = [n for n in names if n.lower().endswith(".apk")]
    bundletool = "toc.pb" in names
    if bundletool:
        members = [n for n in members if n.startswith("splits/")]
    if not members:
        raise PackageError("Không tìm thấy APK nào trong gói")
    if len(members) > MAX_APKS:
        raise PackageError("Gói chứa quá nhiều APK")
    obb_members = [n for n in names if n.lower().endswith(".obb")]
    total = sum(archive.getinfo(n).file_size for n in members + obb_members)
    if total > MAX_TOTAL:
        raise PackageError("Gói sau khi giải nén quá lớn")

    parsed: list[tuple[str, _Apk, int]] = []
    for index, member in enumerate(members):
        size = archive.getinfo(member).file_size
        if size > shutil.disk_usage(workdir).free:
            raise PackageError("Không đủ dung lượng trống để đọc gói")
        temporary = workdir / f"{index:04d}.apk"
        extract_member(archive, member, temporary)
        parsed.append((member, _inspect_apk(temporary), size))
        temporary.unlink()

    bases = [apk for _, apk, _ in parsed if not apk.split]
    splits = [apk.split for _, apk, _ in parsed]
    if len(bases) != 1 or len(set(splits)) != len(splits):
        hint = " Với tệp .apks của bundletool, hãy dùng bundletool." if bundletool else ""
        raise PackageError("Gói phải có đúng một APK gốc và các phần không trùng nhau." + hint)
    base = bases[0]
    if any(apk.package != base.package for _, apk, _ in parsed):
        raise PackageError("Các APK trong gói thuộc nhiều ứng dụng khác nhau")

    obbs: list[ObbEntry] = []
    for member in obb_members:
        filename = member.rsplit("/", 1)[-1]
        match = OBB_NAME.fullmatch(filename)
        if not match or match.group(2) != base.package:
            raise PackageError(f"Tên tệp dữ liệu OBB không hợp lệ: {filename}")
        obbs.append(ObbEntry(member, filename, archive.getinfo(member).file_size))
    if len({obb.filename for obb in obbs}) != len(obbs):
        raise PackageError("Gói có tệp OBB trùng tên")

    xapk = _metadata(archive, "manifest.json")
    apkm = _metadata(archive, "info.json")
    if xapk.get("package_name"):
        kind, label = "xapk", xapk.get("name")
    elif apkm.get("pname"):
        kind, label = "apkm", apkm.get("app_name") or apkm.get("apk_title")
    else:
        kind, label = "apks", None
    declared = xapk.get("package_name") or apkm.get("pname")
    if declared and declared != base.package:
        raise PackageError("Thông tin gói không khớp với APK bên trong")

    abis = {abi for _, apk, _ in parsed for abi in apk.abis}
    abis |= {split_abi(apk.split) for _, apk, _ in parsed if split_abi(apk.split)}
    permissions = dict.fromkeys(p for _, apk, _ in parsed for p in apk.permissions)
    version_name = base.version_name or str(xapk.get("version_name") or "")
    return PackageInfo(
        path=path,
        kind=kind,
        package=base.package,
        label=str(label)[:120] if label else base.package,
        version_name=version_name or str(apkm.get("release_version") or ""),
        version_code=base.version_code,
        min_sdk=base.min_sdk,
        target_sdk=base.target_sdk,
        permissions=tuple(permissions),
        abis=tuple(sorted(abis)),
        apks=tuple(
            ApkEntry(member, apk.split, split_abi(apk.split), size) for member, apk, size in parsed
        ),
        obbs=tuple(obbs),
        icon=_icon(archive),
    )


def inspect(path: Path, workdir: Path | None = None) -> PackageInfo:
    """Inspect an APK or an APK bundle."""
    path = Path(path)
    if not path.is_file():
        raise PackageError(f"Không tìm thấy tệp: {path}")
    with _open_zip(path) as archive:
        if "AndroidManifest.xml" in archive.namelist():
            return _single(path)
        if workdir is not None:
            workdir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="inspect-", dir=workdir) as temporary:
            return _bundle(path, archive, Path(temporary))
