"""The Android layer and package installation, with Waydroid and adb faked."""

from __future__ import annotations

from pathlib import Path

import pytest

import apk_factory
from fakes import FakeRunner, write
from senos.android import cli
from senos.android.adb import Adb
from senos.android.waydroid import AndroidError, Waydroid, parse_app_list, parse_status
from senos.common.runner import Result
from senos.pkg.inspect import inspect
from senos.pkg.install import PackageInstaller
from senos.pkg.web import PackageService, describe

RUNNING = "Session:\tRUNNING\nContainer:\tRUNNING\nIP address:\t192.168.240.112\n"
LIST = "Name: Settings\npackageName: com.android.settings\ncategories:\n"


class FakeAndroid:
    """State shared by the fake ``waydroid`` and ``adb`` programs."""

    def __init__(self, tmp_path: Path, *, adb: str = "device", appears: bool = True) -> None:
        self.adb_state = adb
        self.appears = appears
        self.installed: list[str] = ["com.android.settings"]
        self.running = True
        self.spawned: list[list[str]] = []
        self.runner = FakeRunner({"waydroid": self._waydroid, "adb": self._adb})
        config = write(tmp_path / "waydroid.cfg", "[waydroid]\n")
        now = [0.0]
        self.waydroid = Waydroid(
            self.runner,
            config=config,
            which=lambda name: f"/usr/bin/{name}",
            spawn=self._spawn,
            sleep=lambda seconds: now.__setitem__(0, now[0] + seconds),
            clock=lambda: now[0],
        )
        self.installer = PackageInstaller(
            self.waydroid,
            Adb(self.runner, which=lambda name: f"/usr/bin/{name}"),
            workdir=tmp_path / "cache",
            sleep=lambda _s: None,
            confirm_attempts=3,
        )

    def _spawn(self, argv: list[str]) -> None:
        self.spawned.append(argv)
        self.running = True

    def _waydroid(self, argv, _input) -> Result:
        if argv[1] == "status":
            return Result(0, RUNNING if self.running else "Session:\tSTOPPED\n")
        if argv[1:3] == ("app", "list"):
            names = "".join(f"packageName: {name}\n" for name in self.installed)
            return Result(0, names)
        if argv[1:3] == ("app", "install") and self.appears:
            self.installed.append("vn.senos.demo")
        return Result(0)

    def _adb(self, argv, _input) -> Result:
        if "get-state" in argv:
            if self.adb_state == "device":
                return Result(0, "device\n")
            return Result(1, "", f"error: device {self.adb_state}")
        if "install" in argv or "install-multiple" in argv:
            return Result(0, "Success\n")
        return Result(0)


def test_parsers() -> None:
    assert parse_status(RUNNING)["IP address"] == "192.168.240.112"
    assert parse_app_list(LIST) == {"com.android.settings"}
    assert parse_status("") == {} and parse_app_list("nonsense") == set()


def test_not_ready_messages(tmp_path: Path) -> None:
    missing = Waydroid(FakeRunner(), config=tmp_path / "x", which=lambda _n: None)
    with pytest.raises(AndroidError, match="chưa cài"):
        missing.require_ready()
    unset = Waydroid(FakeRunner(), config=tmp_path / "x", which=lambda n: n)
    with pytest.raises(AndroidError, match="setup"):
        unset.require_ready()


def test_session_is_started_when_needed(tmp_path: Path) -> None:
    android = FakeAndroid(tmp_path)
    android.running = False
    android.waydroid.show_full_ui()
    assert android.spawned == [["waydroid", "session", "start"], ["waydroid", "show-full-ui"]]


def test_start_gives_up_after_a_timeout(tmp_path: Path) -> None:
    android = FakeAndroid(tmp_path)
    android.installed = []  # Android never finishes booting
    with pytest.raises(AndroidError, match="quá lâu"):
        android.waydroid.ensure_running(timeout=10)


def test_desktop_mode(tmp_path: Path) -> None:
    android = FakeAndroid(tmp_path)
    android.waydroid.set_multi_windows(True)
    assert android.runner.calls[-2][-2:] == ("persist.waydroid.multi_windows", "true")


def test_adb_refuses_a_strange_address() -> None:
    with pytest.raises(AndroidError):
        Adb(FakeRunner()).connect("192.168.1.1; reboot")


@pytest.mark.parametrize(
    ("reply", "state"), [("unauthorized", "unauthorized"), ("x", "unavailable")]
)
def test_adb_states(tmp_path: Path, reply: str, state: str) -> None:
    android = FakeAndroid(tmp_path, adb=reply)
    assert android.installer.adb.state("1.2.3.4:5555") == state


def test_adb_failure_is_not_reported_as_success() -> None:
    runner = FakeRunner({"adb": "Failure [INSTALL_FAILED_NO_MATCHING_ABIS]\n"})
    with pytest.raises(AndroidError, match="NO_MATCHING_ABIS"):
        Adb(runner).install("1.2.3.4:5555", [Path("/a.apk")])


def test_split_package_through_adb(tmp_path: Path) -> None:
    android = FakeAndroid(tmp_path)
    path = apk_factory.make_bundle(tmp_path / "a.xapk", obb="main.1.vn.senos.demo.obb")
    outcome = android.installer.install(inspect(path))
    assert outcome.confirmed
    adb = android.runner.ran("adb")
    install = next(call for call in adb if "install-multiple" in call)
    assert sum(arg.endswith(".apk") for arg in install) == 3
    push = next(call for call in adb if "push" in call)
    assert push[-1] == "/sdcard/Android/obb/vn.senos.demo/main.1.vn.senos.demo.obb"
    assert list((tmp_path / "cache").iterdir()) == []


@pytest.mark.parametrize(("appears", "confirmed"), [(True, True), (False, False)])
def test_single_apk_without_adb_is_confirmed_honestly(
    tmp_path: Path, appears: bool, confirmed: bool
) -> None:
    android = FakeAndroid(tmp_path, adb="unauthorized", appears=appears)
    outcome = android.installer.install(inspect(apk_factory.make_apk(tmp_path / "a.apk")))
    assert outcome.confirmed is confirmed
    assert any(call[1:3] == ("app", "install") for call in android.runner.ran("waydroid"))


def test_update_without_adb_is_never_claimed_as_confirmed(tmp_path: Path) -> None:
    android = FakeAndroid(tmp_path, adb="unauthorized")
    android.installed.append("vn.senos.demo")
    outcome = android.installer.install(inspect(apk_factory.make_apk(tmp_path / "a.apk")))
    assert not outcome.confirmed and "đã có sẵn" in outcome.message


def test_split_package_without_adb_explains_what_to_do(tmp_path: Path) -> None:
    android = FakeAndroid(tmp_path, adb="unauthorized")
    with pytest.raises(AndroidError, match="Gỡ lỗi USB"):
        android.installer.install(inspect(apk_factory.make_bundle(tmp_path / "a.xapk")))


def test_package_window_service(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))
    android = FakeAndroid(tmp_path)
    service = PackageService(apk_factory.make_apk(tmp_path / "a.apk"), android.installer)
    assert service.info and describe(service.info)["package"] == "vn.senos.demo"
    assert "chưa được cài" in service.launch()
    assert service.start() == ""
    service.wait()
    assert service.state["phase"] == "done"
    assert service.launch() == ""


def test_package_window_reports_failures(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))
    broken = write(tmp_path / "x.apk", "not a zip")
    service = PackageService(broken, FakeAndroid(tmp_path).installer)
    assert service.info is None and service.start() == service.load_error != ""
    android = FakeAndroid(tmp_path)
    android.runner.fail = ["waydroid"]
    failing = PackageService(apk_factory.make_apk(tmp_path / "a.apk"), android.installer)
    failing.start()
    failing.wait()
    assert failing.state["phase"] == "failed" and failing.state["message"]


def run(android: FakeAndroid, *argv: str) -> int:
    return cli.run(cli.build_parser().parse_args(argv), android.waydroid)


def test_cli_commands(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    android = FakeAndroid(tmp_path)
    for argv in (["status"], ["apps"], ["start"], ["stop"], ["desktop-mode", "off"]):
        assert run(android, *argv) == 0
    assert run(android, "launch", "com.android.settings") == 0
    assert "com.android.settings" in capsys.readouterr().out


def test_setup_and_certify_need_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli.os, "geteuid", lambda: 1000)
    android = FakeAndroid(tmp_path)
    for command in ("setup", "certify"):
        with pytest.raises(AndroidError, match="sudo"):
            run(android, command)
    assert android.runner.calls == []


@pytest.mark.parametrize(("flags", "image"), [([], "GAPPS"), (["--vanilla"], "VANILLA")])
def test_setup_downloads_the_chosen_image(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, flags: list[str], image: str
) -> None:
    monkeypatch.setattr(cli.os, "geteuid", lambda: 0)
    monkeypatch.setattr(cli, "binder_available", lambda root=Path("/"): True)
    android = FakeAndroid(tmp_path)
    run(android, "setup", "--force", *flags)
    assert ("waydroid", "init", "-s", image, "-f") in android.runner.calls
    assert android.runner.calls[-1][:3] == ("systemctl", "enable", "--now")


def test_certify_prints_the_android_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli.os, "geteuid", lambda: 0)
    android = FakeAndroid(tmp_path)
    android.runner.replies["waydroid"] = "1234567890\n"
    run(android, "certify")
    output = capsys.readouterr().out
    assert "1234567890" in output and cli.CERTIFY_URL in output
    android.runner.replies["waydroid"] = "Error: no such table\n"
    with pytest.raises(AndroidError, match="Android ID"):
        run(android, "certify")


def test_doctor(tmp_path: Path) -> None:
    write(tmp_path / "proc/filesystems", "nodev\tbinder\n")
    results = cli.doctor(FakeAndroid(tmp_path).waydroid, tmp_path)
    assert all(passed for passed, check, _ in results if check != "Có công cụ adb")
    assert "libndk" in cli.arm_advice("amd") and "libhoudini" in cli.arm_advice("intel")
