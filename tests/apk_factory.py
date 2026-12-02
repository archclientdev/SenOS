"""Build small but structurally real Android packages for tests and screenshots."""

from __future__ import annotations

import json
import struct
import zipfile
from collections.abc import Sequence
from pathlib import Path

RESOURCE_IDS = {
    "name": 0x01010003,
    "minSdkVersion": 0x0101020C,
    "versionCode": 0x0101021B,
    "versionName": 0x0101021C,
    "targetSdkVersion": 0x01010270,
}
NONE = 0xFFFFFFFF
Element = tuple[str, Sequence[tuple[str, str | int | bool]]]


def _chunk(kind: int, header: bytes, body: bytes = b"") -> bytes:
    header_size = 8 + len(header)
    return struct.pack("<HHI", kind, header_size, header_size + len(body)) + header + body


def _length8(value: int) -> bytes:
    if value < 0x80:
        return bytes([value])
    return bytes([0x80 | (value >> 8), value & 0xFF])


def _string_pool(strings: list[str], utf8: bool) -> bytes:
    offsets, data = [], b""
    for text in strings:
        offsets.append(len(data))
        if utf8:
            raw = text.encode("utf-8")
            data += _length8(len(text)) + _length8(len(raw)) + raw + b"\0"
        else:
            raw = text.encode("utf-16-le")
            data += struct.pack("<H", len(raw) // 2) + raw + b"\0\0"
    data += b"\0" * (-len(data) % 4)
    start = 28 + 4 * len(strings)
    header = struct.pack("<IIIII", len(strings), 0, 0x100 if utf8 else 0, start, 0)
    body = struct.pack(f"<{len(offsets)}I", *offsets) + data
    return _chunk(0x0001, header, body)


def axml(elements: Sequence[Element], *, utf8: bool = True, strip_names: bool = False) -> bytes:
    """Encode elements as Android binary XML."""
    used = {name for _, attributes in elements for name, _ in attributes}
    framework = [name for name in RESOURCE_IDS if name in used]
    strings = ["" if strip_names else name for name in framework]
    index: dict[str, int] = {name: position for position, name in enumerate(framework)}

    def intern(text: str) -> int:
        if text not in index:
            index[text] = len(strings)
            strings.append(text)
        return index[text]

    nodes = b""
    for tag, attributes in elements:
        encoded = b""
        for name, value in attributes:
            raw, kind, data = NONE, 0x10, 0
            if isinstance(value, bool):
                kind, data = 0x12, 0xFFFFFFFF if value else 0
            elif isinstance(value, int):
                data = value & 0xFFFFFFFF
            else:
                raw = data = intern(value)
                kind = 0x03
            encoded += struct.pack("<IIIHBBI", NONE, intern(name), raw, 8, 0, kind, data)
        extension = struct.pack("<IIHHHHHH", NONE, intern(tag), 20, 20, len(attributes), 0, 0, 0)
        nodes += _chunk(0x0102, struct.pack("<II", 1, NONE), extension + encoded)

    resources = struct.pack(f"<{len(framework)}I", *(RESOURCE_IDS[n] for n in framework))
    body = _string_pool(strings, utf8) + _chunk(0x0180, b"", resources) + nodes
    return _chunk(0x0003, b"", body)


def manifest(
    package: str,
    *,
    version_name: str = "1.0",
    version_code: int = 1,
    split: str = "",
    min_sdk: int = 24,
    permissions: Sequence[str] = (),
    **options: bool,
) -> bytes:
    attributes: list[tuple[str, str | int | bool]] = [("versionCode", version_code)]
    if not split:
        attributes.append(("versionName", version_name))
    attributes.append(("package", package))
    if split:
        attributes.append(("split", split))
    elements: list[Element] = [
        ("manifest", attributes),
        ("uses-sdk", [("minSdkVersion", min_sdk), ("targetSdkVersion", 34)]),
    ]
    elements += [("uses-permission", [("name", name)]) for name in permissions]
    return axml(elements, **options)


def make_apk(
    path: Path,
    package: str = "vn.senos.demo",
    *,
    abis: Sequence[str] = (),
    padding: int = 0,
    **options: object,
) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("AndroidManifest.xml", manifest(package, **options))  # type: ignore[arg-type]
        archive.writestr("classes.dex", b"dex\n035\0" + b"\0" * padding)
        for abi in abis:
            archive.writestr(f"lib/{abi}/libdemo.so", b"\x7fELF")
    return path


def make_bundle(
    path: Path,
    package: str = "vn.senos.demo",
    *,
    splits: Sequence[str] = ("config.arm64_v8a", "config.x86_64", "config.vi"),
    kind: str = "xapk",
    obb: str | None = None,
    icon: bytes | None = None,
    label: str = "Ứng dụng mẫu",
    version_name: str = "2.4.1",
    permissions: Sequence[str] = (),
    padding: int = 0,
    extra: dict[str, bytes] | None = None,
) -> Path:
    scratch = path.parent / f".{path.name}.parts"
    scratch.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        base = make_apk(
            scratch / "base.apk",
            package,
            version_name=version_name,
            permissions=permissions,
            padding=padding,
        )
        archive.write(base, "base.apk")
        for split in splits:
            abi = split.removeprefix("config.")
            abis = {"arm64_v8a": ["arm64-v8a"], "x86_64": ["x86_64"]}.get(abi, [])
            part = make_apk(scratch / f"{split}.apk", package, split=split, abis=abis)
            archive.write(part, f"{split}.apk")
        if kind == "xapk":
            archive.writestr(
                "manifest.json",
                json.dumps({"xapk_version": 2, "package_name": package, "name": label}),
            )
        elif kind == "apkm":
            archive.writestr("info.json", json.dumps({"pname": package, "app_name": label}))
        if obb:
            archive.writestr(f"Android/obb/{package}/{obb}", b"obb-data")
        if icon:
            archive.writestr("icon.png", icon)
        for name, data in (extra or {}).items():
            archive.writestr(name, data)
    for leftover in scratch.iterdir():
        leftover.unlink()
    scratch.rmdir()
    return path
