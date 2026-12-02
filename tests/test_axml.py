from __future__ import annotations

import contextlib
import random

import pytest

import apk_factory
from senos.pkg import axml

PERMISSIONS = ("android.permission.INTERNET", "android.permission.CAMERA")


@pytest.mark.parametrize("utf8", [True, False])
@pytest.mark.parametrize("strip_names", [True, False])
def test_reads_manifests(utf8: bool, strip_names: bool) -> None:
    data = apk_factory.manifest(
        "vn.senos.sen",
        version_name="Phiên bản 2 🌸",
        version_code=42,
        permissions=PERMISSIONS,
        utf8=utf8,
        strip_names=strip_names,
    )
    manifest, sdk, *permissions = axml.parse(data)
    assert manifest.tag == "manifest"
    assert manifest.attributes == {
        "package": "vn.senos.sen",
        "versionName": "Phiên bản 2 🌸",
        "versionCode": 42,
    }
    assert sdk.attributes == {"minSdkVersion": 24, "targetSdkVersion": 34}
    assert [p.attributes["name"] for p in permissions] == list(PERMISSIONS)


def test_long_strings_and_booleans() -> None:
    long = "a" * 300
    data = apk_factory.axml([("x", [("label", long), ("flag", True), ("n", -5)])])
    assert axml.parse(data)[0].attributes == {"label": long, "flag": True, "n": -5}


@pytest.mark.parametrize("data", [b"", b"PK\x03\x04", b"<manifest/>", b"\x03\x00\x08\x00"])
def test_rejects_other_files(data: bytes) -> None:
    with pytest.raises(axml.AxmlError):
        axml.parse(data)


@pytest.mark.parametrize("utf8", [True, False])
def test_every_truncation_is_handled(utf8: bool) -> None:
    data = apk_factory.manifest("a.b", permissions=PERMISSIONS, utf8=utf8)
    for length in range(len(data)):
        with pytest.raises(axml.AxmlError):
            axml.parse(data[:length])


@pytest.mark.parametrize("utf8", [True, False])
def test_corrupted_bytes_never_crash(utf8: bool) -> None:
    """Damaged input may parse or be refused, but must not raise anything else."""
    original = apk_factory.manifest("a.b", permissions=PERMISSIONS, utf8=utf8)
    rng = random.Random(1234)
    for _ in range(6000):
        data = bytearray(original)
        for _ in range(rng.randint(1, 6)):
            position = rng.randrange(len(data))
            data[position] = rng.choice((0, 1, 0x7F, 0x80, 0xFF, rng.randrange(256)))
        with contextlib.suppress(axml.AxmlError):
            axml.parse(bytes(data))
