"""Android prepared in the background: state file, service, autostart, registration."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from fakes import write
from senos.android import background, cli, provision
from senos.android.waydroid import AndroidError
from senos.installer.config import InstallConfig
from senos.installer.plan import ANDROID_SERVICE, ANDROID_STATE, PlanOptions, build_plan
from test_android import FakeAndroid, run
from test_plan import DISK

ROOT = Path(__file__).resolve().parent.parent
UNIT = ROOT / "rootfs/installed/usr/lib/systemd/system" / ANDROID_SERVICE
GIB = 1024**3


@pytest.fixture
def state(tmp_path: Path) -> Path:
    return tmp_path / "state/android.state"


def unprepared(tmp_path: Path) -> FakeAndroid:
    """A machine with Waydroid installed but no image yet."""
    android = FakeAndroid(tmp_path)
    android.waydroid.config.unlink()
    return android


def calls(android: FakeAndroid, program: str) -> list[tuple[str, ...]]:
    return [call for call in android.runner.calls if call[0] == program]


# -- state file ---------------------------------------------------------------


def test_state_roundtrip_and_permissions(state: Path) -> None:
    provision.write(state, provision.RETRYING, "không có\nmạng " * 100)
    progress = provision.read(state)
    assert progress is not None and progress.state == provision.RETRYING
    assert "\n" not in progress.detail and len(progress.detail) <= 300
    assert state.stat().st_mode & 0o777 == 0o644
    assert [path.name for path in state.parent.iterdir()] == [state.name]


@pytest.mark.parametrize("text", [b"", b"nonsense", b"\xff\xfe", b"READY"])
def test_damaged_state_is_ignored(state: Path, text: bytes) -> None:
    state.parent.mkdir(parents=True)
    state.write_bytes(text)
    assert provision.read(state) is None
    assert provision.read(state.parent / "missing") is None


# -- provisioning service -----------------------------------------------------


@pytest.fixture
def root_user(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli.os, "geteuid", lambda: 0)
    monkeypatch.setattr(cli, "binder_available", lambda root=Path("/"): True)


def test_provision_downloads_then_marks_ready(tmp_path: Path, state: Path, root_user: None) -> None:
    android = unprepared(tmp_path)
    assert run_with_state(android, state, "provision") == 0
    assert ("waydroid", "init", "-s", "GAPPS") in android.runner.calls
    assert android.runner.calls[-1] == (
        "systemctl", "enable", "--now", "waydroid-container.service",
    )  # fmt: skip
    assert provision.read(state) == provision.Progress(provision.READY)


def run_with_state(android: FakeAndroid, state: Path, *argv: str) -> int:
    return cli.run(cli.build_parser().parse_args(argv), android.waydroid, state)


def test_download_failure_is_retried_later(tmp_path: Path, state: Path, root_user: None) -> None:
    android = unprepared(tmp_path)
    android.runner.fail.append("waydroid")
    assert run_with_state(android, state, "provision") == 1
    progress = provision.read(state)
    assert progress is not None and progress.state == provision.RETRYING


def test_missing_package_stops_retrying(
    tmp_path: Path, state: Path, root_user: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    android = unprepared(tmp_path)
    monkeypatch.setattr(android.waydroid, "_which", lambda name: None)
    assert run_with_state(android, state, "provision") == provision.PERMANENT_EXIT
    progress = provision.read(state)
    assert progress is not None and progress.state == provision.BLOCKED
    assert "waydroid" in progress.detail.lower()


def test_kernel_without_binder_stops_retrying(
    tmp_path: Path, state: Path, root_user: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli, "binder_available", lambda root=Path("/"): False)
    android = unprepared(tmp_path)
    assert run_with_state(android, state, "provision") == provision.PERMANENT_EXIT
    assert calls(android, "waydroid") == []


def test_provision_does_not_download_twice(tmp_path: Path, state: Path, root_user: None) -> None:
    android = FakeAndroid(tmp_path)  # already has its configuration
    assert run_with_state(android, state, "provision") == 0
    assert not [call for call in calls(android, "waydroid") if call[1] == "init"]
    assert provision.read(state) == provision.Progress(provision.READY)


def test_provision_needs_root(tmp_path: Path, state: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli.os, "geteuid", lambda: 1000)
    with pytest.raises(AndroidError, match="sudo"):
        run_with_state(unprepared(tmp_path), state, "provision")
    assert not state.exists()


def test_unit_matches_the_code() -> None:
    text = UNIT.read_text(encoding="utf-8")
    assert f"RestartPreventExitStatus={provision.PERMANENT_EXIT}\n" in text
    assert "ExecStart=/usr/bin/senos-android provision\n" in text
    assert "ConditionPathExists=!/var/lib/waydroid/waydroid.cfg\n" in text
    assert re.search(r"^Restart=on-failure$", text, re.M) and "After=network-online.target" in text
    assert provision.UNIT == ANDROID_SERVICE
    assert "/usr/bin/senos-android 0:0 755" in (ROOT / "rootfs/permissions.list").read_text()


# -- installer ----------------------------------------------------------------


def plan_actions(android: bool) -> tuple[list[tuple[str, ...]], list[str]]:
    steps = build_plan(
        InstallConfig(disk=DISK.path, username="sen", password="x", android=android),
        DISK,
        PlanOptions(packages=("base",)),
    )
    actions = [action for step in steps for action in step.actions]
    commands = [tuple(a.argv) for a in actions if hasattr(a, "argv")]
    written = [a.path for a in actions if hasattr(a, "path") and hasattr(a, "content")]
    return commands, written


@pytest.mark.parametrize("android", [True, False])
def test_installer_enables_the_service_only_with_android(android: bool) -> None:
    commands, written = plan_actions(android)
    enabled = {part for command in commands if "enable" in command for part in command}
    assert (ANDROID_SERVICE in enabled) is android
    assert (ANDROID_STATE in written) is android


# -- what the user sees -------------------------------------------------------


@pytest.mark.parametrize(
    ("states", "expected"),
    [
        (provision.PENDING, "khi máy có mạng"),
        (provision.DOWNLOADING, "đang được tải"),
        (provision.RETRYING, "kiểm tra kết nối mạng"),
        (provision.BLOCKED, "Không chuẩn bị được"),
    ],
)
def test_icons_explain_instead_of_failing(
    tmp_path: Path, state: Path, states: str, expected: str
) -> None:
    android = unprepared(tmp_path)
    provision.write(state, states, "lý do")
    with pytest.raises(AndroidError, match=expected):
        run_with_state(android, state, "open")
    notices = calls(android, "notify-send")
    assert len(notices) == 1 and expected in notices[0][-1]
    assert calls(android, "pkexec") == []


def test_machine_without_state_asks_for_the_service(tmp_path: Path, state: Path) -> None:
    android = unprepared(tmp_path)
    with pytest.raises(AndroidError, match="bắt đầu tải"):
        run_with_state(android, state, "play")
    assert calls(android, "pkexec") == [
        ("pkexec", "systemctl", "start", "--no-block", ANDROID_SERVICE)
    ]


def test_machine_without_waydroid_says_so(
    tmp_path: Path, state: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    android = unprepared(tmp_path)
    monkeypatch.setattr(android.waydroid, "_which", lambda name: None)
    with pytest.raises(AndroidError, match="không kèm Android"):
        run_with_state(android, state, "open")
    assert calls(android, "pkexec") == []


def test_status_explains_when_not_ready(
    tmp_path: Path, state: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    provision.write(state, provision.DOWNLOADING)
    assert run_with_state(unprepared(tmp_path), state, "status") == 1
    assert "đang được tải" in capsys.readouterr().out


def test_ready_machine_opens_android(tmp_path: Path, state: Path) -> None:
    android = FakeAndroid(tmp_path)
    assert run_with_state(android, state, "open") == 0
    assert ["waydroid", "show-full-ui"] in android.spawned


# -- autostart ----------------------------------------------------------------


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def sleep(self, seconds: float) -> None:
        self.now += seconds

    def __call__(self) -> float:
        return self.now


def start(
    android: FakeAndroid,
    state: Path,
    *,
    memory: int = 16 * GIB,
    battery: tuple[int, bool] | None = None,
    opted_out: bool = False,
    clock: Clock | None = None,
    sleep=None,
) -> Clock:
    clock = clock or Clock()
    background.autostart(
        android.waydroid,
        state=state,
        memory=memory,
        battery=battery,
        opted_out=opted_out,
        sleep=sleep or clock.sleep,
        clock=clock,
    )
    return clock


def titles(android: FakeAndroid) -> list[str]:
    return [call[-2] for call in calls(android, "notify-send")]


def test_waits_for_the_download_then_warms_up(tmp_path: Path, state: Path) -> None:
    android = unprepared(tmp_path)
    provision.write(state, provision.DOWNLOADING)
    clock = Clock()

    def sleep(seconds: float) -> None:
        clock.sleep(seconds)
        if clock.now >= 90:
            provision.write(state, provision.READY)
            write(android.waydroid.config, "[waydroid]\n")

    start(android, state, clock=clock, sleep=sleep)
    assert titles(android) == ["Đang chuẩn bị Android", "Android đã sẵn sàng"]
    assert clock.now == 90
    assert ("waydroid", "app", "list") in android.runner.calls  # ensure_running checked it


@pytest.mark.parametrize("memory", [4 * GIB, 7 * GIB])
def test_small_machines_do_not_warm_up(tmp_path: Path, state: Path, memory: int) -> None:
    android = FakeAndroid(tmp_path)
    start(android, state, memory=memory)
    assert calls(android, "waydroid") == []


@pytest.mark.parametrize(
    "options",
    [{"battery": (80, True)}, {"opted_out": True}],
)
def test_battery_and_opt_out_keep_android_asleep(
    tmp_path: Path, state: Path, options: dict
) -> None:
    android = FakeAndroid(tmp_path)
    start(android, state, **options)
    assert calls(android, "waydroid") == []


def test_charging_laptop_and_desktop_warm_up(tmp_path: Path, state: Path) -> None:
    for battery in ((80, False), None):
        android = FakeAndroid(tmp_path)
        android.running = False
        start(android, state, battery=battery)
        assert android.spawned == [["waydroid", "session", "start"]]


@pytest.mark.parametrize("final", [provision.BLOCKED, None])
def test_nothing_to_wait_for(tmp_path: Path, state: Path, final: str | None) -> None:
    android = unprepared(tmp_path)
    if final:
        provision.write(state, final, "x")
    clock = start(android, state)
    assert clock.now == 0 and titles(android) == []


def test_waiting_has_a_limit(tmp_path: Path, state: Path) -> None:
    android = unprepared(tmp_path)
    provision.write(state, provision.RETRYING, "mạng")
    clock = start(android, state)
    assert background.WAIT_LIMIT <= clock.now < background.WAIT_LIMIT + background.POLL
    assert titles(android) == ["Đang chuẩn bị Android"]


def test_failure_to_warm_up_is_not_fatal(
    tmp_path: Path, state: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    android = FakeAndroid(tmp_path)
    android.running = False
    android.waydroid._spawn = lambda argv: None  # session never comes up
    start(android, state)
    assert "khởi động quá lâu" in capsys.readouterr().err


def test_keep_ready_switch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    android = FakeAndroid(tmp_path)
    run(android, "keep-ready", "off")
    assert background.opt_out_file().is_file()
    run(android, "keep-ready", "on")
    assert not background.opt_out_file().exists()
    run(android, "keep-ready", "on")  # twice is fine


def test_autostart_only_runs_inside_the_desktop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("HYPRLAND_INSTANCE_SIGNATURE", raising=False)
    assert run(FakeAndroid(tmp_path), "autostart") == 1
    assert "desktop SenOS" in capsys.readouterr().err


def test_one_autostart_per_desktop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setenv("HYPRLAND_INSTANCE_SIGNATURE", "abc")
    android = FakeAndroid(tmp_path)
    seen: list[str] = []

    def autostart(*args: object, **kwargs: object) -> None:
        seen.append("outer")
        cli._autostart(android.waydroid, tmp_path / "none")  # a second one returns at once

    monkeypatch.setattr(background, "autostart", autostart)
    assert cli._autostart(android.waydroid, tmp_path / "none") == 0
    assert seen == ["outer"]


# -- CH Play registration -----------------------------------------------------


def registration(android: FakeAndroid, reply: tuple[int, str, str]) -> None:
    from senos.common.runner import Result

    android.runner.replies["pkexec"] = lambda argv, text: Result(*reply)


def test_registration_copies_the_id_and_opens_the_form(tmp_path: Path) -> None:
    android = FakeAndroid(tmp_path)
    registration(android, (0, "3456789012345678901\n", ""))
    run(android, "register")
    assert ("pkexec", "/usr/bin/senos-android", "certify", "--id-only") in android.runner.calls
    assert android.spawned == [["wl-copy", "3456789012345678901"], ["xdg-open", cli.CERTIFY_URL]]
    assert titles(android) == ["Đăng ký CH Play"]


@pytest.mark.parametrize(
    ("reply", "message"),
    [
        ((126, "", ""), "Đã hủy"),
        ((127, "", ""), "Đã hủy"),
        ((1, "", "Lỗi: Chưa đọc được Android ID"), "Chưa đọc được Android ID"),
        ((0, "not-a-number\n", ""), "Chưa đọc được Android ID"),
    ],
)
def test_registration_failures_open_nothing(
    tmp_path: Path, reply: tuple[int, str, str], message: str
) -> None:
    android = FakeAndroid(tmp_path)
    registration(android, reply)
    with pytest.raises(AndroidError, match=message):
        run(android, "register")
    assert android.spawned == []


def test_certify_can_print_only_the_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli.os, "geteuid", lambda: 0)
    android = FakeAndroid(tmp_path)
    android.runner.replies["waydroid"] = "1234567890\n"
    run(android, "certify", "--id-only")
    assert capsys.readouterr().out == "1234567890\n"
