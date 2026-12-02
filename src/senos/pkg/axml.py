"""A small reader for Android's binary XML, enough to inspect a manifest.

``AndroidManifest.xml`` inside an APK is a sequence of chunks: a string pool,
an optional table of resource ids and then one chunk per XML node. The file
comes from an untrusted download, so every offset is bounds-checked.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

CHUNK_XML = 0x0003
CHUNK_STRING_POOL = 0x0001
CHUNK_RESOURCE_MAP = 0x0180
CHUNK_START_ELEMENT = 0x0102

UTF8_FLAG = 1 << 8
NO_STRING = 0xFFFFFFFF

TYPE_REFERENCE = 0x01
TYPE_STRING = 0x03
TYPE_INT_DEC = 0x10
TYPE_INT_HEX = 0x11
TYPE_INT_BOOLEAN = 0x12

# Framework attribute ids, used when a build strips attribute names.
KNOWN_ATTRIBUTES = {
    0x01010001: "label",
    0x01010002: "icon",
    0x01010003: "name",
    0x0101020C: "minSdkVersion",
    0x0101021B: "versionCode",
    0x0101021C: "versionName",
    0x01010270: "targetSdkVersion",
}

MAX_STRINGS = 200_000
MAX_ELEMENTS = 50_000

Value = str | int | bool


class AxmlError(ValueError):
    """The data is not a well-formed binary XML document."""


@dataclass(frozen=True)
class Element:
    tag: str
    attributes: dict[str, Value]


def _unpack(fmt: str, data: bytes, offset: int) -> tuple[int, ...]:
    if offset < 0 or offset + struct.calcsize(fmt) > len(data):
        raise AxmlError("Tệp manifest bị cắt ngắn")
    return struct.unpack_from(fmt, data, offset)


def _length8(data: bytes, offset: int) -> tuple[int, int]:
    (first,) = _unpack("<B", data, offset)
    if first & 0x80:
        (second,) = _unpack("<B", data, offset + 1)
        return ((first & 0x7F) << 8) | second, offset + 2
    return first, offset + 1


def _length16(data: bytes, offset: int) -> tuple[int, int]:
    (first,) = _unpack("<H", data, offset)
    if first & 0x8000:
        (second,) = _unpack("<H", data, offset + 2)
        return ((first & 0x7FFF) << 16) | second, offset + 4
    return first, offset + 2


def _read_string_pool(chunk: bytes, header_size: int) -> list[str]:
    count, _styles, flags, strings_start, _styles_start = _unpack("<IIIII", chunk, 8)
    if count > MAX_STRINGS:
        raise AxmlError("Bảng chuỗi quá lớn")
    strings: list[str] = []
    for index in range(count):
        (relative,) = _unpack("<I", chunk, header_size + index * 4)
        offset = strings_start + relative
        if flags & UTF8_FLAG:
            _characters, offset = _length8(chunk, offset)
            length, offset = _length8(chunk, offset)
            encoding = "utf-8"
        else:
            units, offset = _length16(chunk, offset)
            length = units * 2
            encoding = "utf-16-le"
        if offset + length > len(chunk):
            raise AxmlError("Chuỗi vượt quá giới hạn")
        strings.append(chunk[offset : offset + length].decode(encoding, errors="replace"))
    return strings


def _string(strings: list[str], index: int) -> str:
    if index == NO_STRING:
        return ""
    if index >= len(strings):
        raise AxmlError("Chỉ số chuỗi không hợp lệ")
    return strings[index]


def _read_element(
    chunk: bytes, header_size: int, strings: list[str], resources: list[int]
) -> Element:
    _namespace, name, start, size, count, *_ = _unpack("<IIHHHHHH", chunk, header_size)
    if size < 20:
        raise AxmlError("Thuộc tính XML không hợp lệ")
    attributes: dict[str, Value] = {}
    for index in range(count):
        offset = header_size + start + index * size
        _ns, name_index, raw, _value_size, _zero, kind, value = _unpack("<IIIHBBI", chunk, offset)
        key = _string(strings, name_index)
        if not key and name_index < len(resources):
            key = KNOWN_ATTRIBUTES.get(resources[name_index], "")
        if not key:
            continue
        result: Value
        if raw != NO_STRING:
            result = _string(strings, raw)
        elif kind == TYPE_STRING:
            result = _string(strings, value)
        elif kind == TYPE_INT_BOOLEAN:
            result = value != 0
        elif kind == TYPE_REFERENCE:
            result = f"@0x{value:08x}"
        elif kind in (TYPE_INT_DEC, TYPE_INT_HEX):
            result = value - (1 << 32) if value & 0x80000000 else value
        else:
            result = value
        attributes[key] = result
    return Element(_string(strings, name), attributes)


def parse(data: bytes) -> list[Element]:
    """Return every element of the document in order of appearance."""
    kind, header_size, total = _unpack("<HHI", data, 0)
    if kind != CHUNK_XML or header_size < 8 or total > len(data):
        raise AxmlError("Không phải XML nhị phân của Android")
    strings: list[str] = []
    resources: list[int] = []
    elements: list[Element] = []
    offset = header_size
    while offset + 8 <= total:
        chunk_kind, chunk_header, chunk_size = _unpack("<HHI", data, offset)
        if chunk_size < 8 or chunk_header > chunk_size or offset + chunk_size > total:
            raise AxmlError("Kích thước khối không hợp lệ")
        chunk = data[offset : offset + chunk_size]
        if chunk_kind == CHUNK_STRING_POOL:
            strings = _read_string_pool(chunk, chunk_header)
        elif chunk_kind == CHUNK_RESOURCE_MAP:
            count = (chunk_size - chunk_header) // 4
            resources = list(_unpack(f"<{count}I", chunk, chunk_header))
        elif chunk_kind == CHUNK_START_ELEMENT:
            if len(elements) >= MAX_ELEMENTS:
                raise AxmlError("Manifest có quá nhiều phần tử")
            elements.append(_read_element(chunk, chunk_header, strings, resources))
        offset += chunk_size
    return elements
