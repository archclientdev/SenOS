from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

import apk_factory
from senos.pkg import inspect as package
from senos.pkg.inspect import PackageError, inspect, select_apks, split_abi, warnings_for

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


def test_single_apk(tmp_path: Path) -> None:
    path = apk_factory.make_apk(tmp_path / "a.apk", "vn.senos.a", abis=["x86_64"], min_sdk=29)
    info = inspect(path)
    assert (info.kind, info.package, info.min_sdk) == ("apk", "vn.senos.a", 29)
    assert info.abis == ("x86_64",) and info.install_size == path.stat().st_size
    assert warnings_for(info) == []


@pytest.mark.parametrize("kind", ["xapk", "apkm", "apks"])
def test_bundles(tmp_path: Path, kind: str) -> None:
    path = apk_factory.make_bundle(
        tmp_path / f"a.{kind}", kind=kind, label="Tên đẹp", icon=PNG,
        obb="main.3.vn.senos.demo.obb",
    )  # fmt: skip
    info = inspect(path, tmp_path / "work")
    assert info.kind == kind and info.package == "vn.senos.demo"
    assert info.version_name == "2.4.1" and info.icon == PNG
    assert info.label == ("vn.senos.demo" if kind == "apks" else "Tên đẹp")
    assert [o.filename for o in info.obbs] == ["main.3.vn.senos.demo.obb"]
    assert list((tmp_path / "work").iterdir()) == []  # nothing is left behind


def test_only_one_cpu_split_is_installed(tmp_path: Path) -> None:
    info = inspect(apk_factory.make_bundle(tmp_path / "a.xapk"))
    chosen = [entry.split for entry in select_apks(info)]
    assert chosen == ["", "config.vi", "config.x86_64"]
    arm = select_apks(info, order=("arm64-v8a",))
    assert "config.arm64_v8a" in [entry.split for entry in arm]


def test_split_abi() -> None:
    assert split_abi("config.arm64_v8a") == "arm64-v8a"
    assert split_abi("feature.config.x86") == "x86"
    assert split_abi("config.vi") == split_abi("") == ""


def test_arm_only_and_new_android_warnings(tmp_path: Path) -> None:
    path = apk_factory.make_apk(tmp_path / "a.apk", abis=["arm64-v8a"], min_sdk=35)
    first, second = warnings_for(inspect(path))
    assert "ARM" in first and "API 35" in second


def test_non_png_icon_is_ignored(tmp_path: Path) -> None:
    path = apk_factory.make_bundle(tmp_path / "a.xapk", icon=b"<svg onload=alert(1)>")
    assert inspect(path).icon is None


@pytest.mark.parametrize("content", [b"", b"hello", b"PK\x05\x06" + b"\0" * 18])
def test_unusable_files(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / "x.apk"
    path.write_bytes(content)
    with pytest.raises(PackageError):
        inspect(path)


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(PackageError, match="Không tìm thấy"):
        inspect(tmp_path / "none.apk")


@pytest.mark.parametrize("name", ["nodots", "a.b;reboot", "../etc.passwd", "a.b c", ""])
def test_dangerous_package_names_are_refused(tmp_path: Path, name: str) -> None:
    with pytest.raises(PackageError, match="Tên gói"):
        inspect(apk_factory.make_apk(tmp_path / "a.apk", name))


def test_lone_split_is_refused(tmp_path: Path) -> None:
    path = apk_factory.make_apk(tmp_path / "a.apk", split="config.vi")
    with pytest.raises(PackageError, match="split"):
        inspect(path)


@pytest.mark.parametrize(
    "obb",
    ["main.1.other.app.obb", "evil.obb", "main.1.vn.senos.demo;x.obb", "main.x.vn.senos.demo.obb"],
)
def test_bad_obb_names_are_refused(tmp_path: Path, obb: str) -> None:
    with pytest.raises(PackageError, match="OBB"):
        inspect(apk_factory.make_bundle(tmp_path / "a.xapk", obb=obb))


def test_archive_paths_are_never_used_on_disk(tmp_path: Path) -> None:
    other = apk_factory.make_apk(tmp_path / "s.apk", "vn.senos.demo", split="config.de")
    path = apk_factory.make_bundle(
        tmp_path / "a.xapk", extra={"../../escape.apk": other.read_bytes()}
    )
    work = tmp_path / "deep" / "work"
    info = inspect(path, work)
    assert "../../escape.apk" in [entry.member for entry in info.apks]
    assert not list(tmp_path.rglob("escape.apk"))


def test_mixed_applications_are_refused(tmp_path: Path) -> None:
    other = apk_factory.make_apk(tmp_path / "o.apk", "other.app", split="config.de")
    path = apk_factory.make_bundle(tmp_path / "a.xapk", extra={"o.apk": other.read_bytes()})
    with pytest.raises(PackageError, match="nhiều ứng dụng"):
        inspect(path)


def test_two_base_apks_are_refused(tmp_path: Path) -> None:
    other = apk_factory.make_apk(tmp_path / "o.apk", "vn.senos.demo")
    path = apk_factory.make_bundle(tmp_path / "a.xapk", extra={"second.apk": other.read_bytes()})
    with pytest.raises(PackageError, match="một APK gốc"):
        inspect(path)


def test_declared_name_must_match(tmp_path: Path) -> None:
    base = apk_factory.make_apk(tmp_path / "base.apk", "vn.senos.demo")
    path = tmp_path / "a.xapk"
    with zipfile.ZipFile(path, "w") as archive:
        archive.write(base, "base.apk")
        archive.writestr("manifest.json", json.dumps({"package_name": "com.bank.app"}))
    with pytest.raises(PackageError, match="không khớp"):
        inspect(path)


def test_empty_bundle(tmp_path: Path) -> None:
    path = tmp_path / "a.xapk"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("readme.txt", "hi")
    with pytest.raises(PackageError, match="Không tìm thấy APK"):
        inspect(path)


def test_size_limits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = apk_factory.make_bundle(tmp_path / "a.xapk", padding=100_000)
    monkeypatch.setattr(package, "MAX_TOTAL", 50_000)
    with pytest.raises(PackageError, match="quá lớn"):
        inspect(path)
    monkeypatch.setattr(package, "MAX_TOTAL", 10**9)
    monkeypatch.setattr(package, "MAX_APKS", 2)
    with pytest.raises(PackageError, match="quá nhiều"):
        inspect(path)
