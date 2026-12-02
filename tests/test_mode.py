"""SenOS modes: policy, applying a profile and the command."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import lua_mock
from fakes import FakeRunner
from senos.mode import cli, policy
from senos.mode.desktop import Desktop, state_directory

ROOT = Path(__file__).resolve().parent.parent
COMMON = ROOT / "rootfs/common"
GIB = 1024**3
PPD_ALL = "  performance:\n    Degraded: no\n\n* balanced:\n\n  power-saver:\n"
PPD_BASIC = "* balanced:\n\n  power-saver:\n"


def machine_root(
    root: Path, *, gib: float = 16, virtual: bool = False, battery: tuple[int, str] | None = None
) -> Path:
    (root / "proc").mkdir(parents=True, exist_ok=True)
    (root / "proc/meminfo").write_text(f"MemTotal: {int(gib * 1024**2)} kB\n")
    flags = "fpu sse2 hypervisor" if virtual else "fpu sse2"
    (root / "proc/cpuinfo").write_text(f"processor\t: 0\nflags\t\t: {flags}\n")
    if battery:
        supply = root / "sys/class/power_supply/BAT0"
        supply.mkdir(parents=True, exist_ok=True)
        (supply / "type").write_text("Battery\n")
        (supply / "capacity").write_text(f"{battery[0]}\n")
        (supply / "status").write_text(f"{battery[1]}\n")
    return root


@pytest.mark.parametrize(
    ("options", "expected"),
    [
        ({}, "beauty"),
        ({"gib": 3.8}, "light"),
        ({"gib": 5.7}, "beauty"),
        ({"virtual": True}, "light"),
        ({"battery": (80, "Discharging")}, "light"),
        ({"battery": (30, "Discharging")}, "saver"),
        ({"battery": (10, "Charging")}, "beauty"),
        ({"gib": 3.8, "battery": (90, "Full")}, "light"),
    ],
)
def test_automatic_choice(tmp_path: Path, options: dict, expected: str) -> None:
    machine = policy.detect(machine_root(tmp_path, **options))
    assert policy.resolve(policy.AUTO, machine) == expected


def test_manual_choice_wins_and_unknown_machine_is_not_penalised(tmp_path: Path) -> None:
    low = policy.detect(machine_root(tmp_path, battery=(5, "Discharging")))
    assert policy.resolve("game", low) == "game"
    unknown = policy.detect(tmp_path / "nothing")
    assert unknown == policy.Machine(0, False, None, False)
    assert policy.resolve(policy.AUTO, unknown) == "beauty"


def test_mouse_battery_is_not_the_laptop_battery(tmp_path: Path) -> None:
    root = machine_root(tmp_path, battery=(5, "Discharging"))
    (root / "sys/class/power_supply/BAT0/scope").write_text("Device\n")
    assert policy.resolve(policy.AUTO, policy.detect(root)) == "beauty"


def test_state_directory_follows_xdg() -> None:
    assert state_directory({"XDG_STATE_HOME": "/s", "HOME": "/h"}) == Path("/s/senos")
    assert state_directory({"HOME": "/h"}) == Path("/h/.local/state/senos")


def make_desktop(tmp_path: Path, listed: str = PPD_ALL, **machine: object) -> Desktop:
    runner = FakeRunner(replies={"powerprofilesctl": listed})
    root = machine_root(tmp_path / "root", **machine)  # type: ignore[arg-type]
    return Desktop(runner, tmp_path / "state", root)


def calls_of(desktop: Desktop) -> list[tuple[str, ...]]:
    assert isinstance(desktop.runner, FakeRunner)
    return desktop.runner.calls


def test_selecting_game_mode_applies_everything(tmp_path: Path) -> None:
    desktop = make_desktop(tmp_path)
    assert desktop.select("game") == "game"
    assert (desktop.state / "mode").read_text() == "game\n"
    assert (desktop.state / "profile").read_text() == "game\n"
    calls = calls_of(desktop)
    assert ("hyprctl", "reload") in calls
    assert ("powerprofilesctl", "set", "performance") in calls
    assert ("pkill", "-RTMIN+8", "-x", "waybar") in calls
    assert sorted(path.name for path in desktop.state.iterdir()) == ["mode", "profile"]


def test_machine_without_performance_profile(tmp_path: Path) -> None:
    desktop = make_desktop(tmp_path, PPD_BASIC)
    desktop.select("game")
    assert ("powerprofilesctl", "set", "balanced") in calls_of(desktop)


def test_refresh_without_change_leaves_the_system_alone(tmp_path: Path) -> None:
    desktop = make_desktop(tmp_path)
    desktop.refresh()
    calls_of(desktop).clear()
    assert desktop.refresh() == ("beauty", False)
    assert calls_of(desktop) == []


def test_missing_tools_do_not_stop_the_switch(tmp_path: Path) -> None:
    desktop = make_desktop(tmp_path)
    desktop.runner = FakeRunner(fail=["hyprctl", "powerprofilesctl", "pkill"])
    assert desktop.select("saver") == "saver"
    assert desktop.profile == "saver"


def test_damaged_state_falls_back_to_automatic(tmp_path: Path) -> None:
    desktop = make_desktop(tmp_path)
    desktop.state.mkdir()
    (desktop.state / "mode").write_text("turbo\n")
    (desktop.state / "profile").write_bytes(b"\xff\xfe")
    assert desktop.choice == "auto" and desktop.profile == ""
    assert desktop.wanted() == "beauty"
    with pytest.raises(ValueError):
        desktop.select("turbo")


def test_watch_follows_the_charger(tmp_path: Path) -> None:
    desktop = make_desktop(tmp_path, battery=(80, "Charging"))
    status = desktop.root / "sys/class/power_supply/BAT0/status"

    def events():
        yield "monitor will print the received events for:\n"
        status.write_text("Discharging\n")
        yield "UDEV  [1.0] change /devices/x/power_supply/BAT0 (power_supply)\n"

    desktop.watch(events())
    assert desktop.profile == "light"
    notices = [call for call in calls_of(desktop) if call[0] == "notify-send"]
    assert len(notices) == 1 and "Chế độ Nhẹ (tự động)" in notices[0]


def test_login_never_signals_a_starting_bar(tmp_path: Path) -> None:
    desktop = make_desktop(tmp_path)
    desktop.watch(iter(()))
    calls = calls_of(desktop)
    assert ("hyprctl", "reload") in calls and ("powerprofilesctl", "set", "balanced") in calls
    assert not [call for call in calls if call[0] == "pkill"]


def test_bar_is_right_before_the_watcher_has_run(tmp_path: Path) -> None:
    desktop = make_desktop(tmp_path, battery=(20, "Discharging"))
    desktop.state.mkdir()
    (desktop.state / "profile").write_text("beauty\n")  # left from the last session
    assert json.loads(cli.waybar_status(desktop))["class"] == "saver"


def test_watch_ends_with_the_compositor(tmp_path: Path) -> None:
    desktop = make_desktop(tmp_path)
    desktop.runner = FakeRunner(fail=[("hyprctl", "version")])
    seen: list[int] = []

    def events():
        for number in range(3):
            seen.append(number)
            yield "UDEV change (power_supply)\n"

    desktop.watch(events())
    assert seen == [0]


def test_only_one_watcher_per_desktop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    desktop = make_desktop(tmp_path)
    started: list[str] = []

    def events():
        started.append("first")
        # A second watcher for the same desktop returns at once.
        cli.watch(make_desktop(tmp_path / "second"), tmp_path, "abc")
        yield from ()

    monkeypatch.setattr(cli, "power_events", events)
    cli.watch(desktop, tmp_path, "abc")
    assert started == ["first"]


def test_menu_selects_the_clicked_row(tmp_path: Path) -> None:
    desktop = make_desktop(tmp_path)

    def pick(argv: object, text: str | None) -> object:
        from senos.common.runner import Result

        assert text is not None
        row = next(line for line in text.splitlines() if "Chơi game" in line)
        return Result(0, row + "\n")

    assert isinstance(desktop.runner, FakeRunner)
    desktop.runner.replies["senos-launcher"] = pick  # type: ignore[assignment]
    cli.menu(desktop)
    assert desktop.choice == "game"


def test_closing_the_menu_changes_nothing(tmp_path: Path) -> None:
    desktop = make_desktop(tmp_path)
    desktop.runner = FakeRunner(fail=["senos-launcher"])
    cli.menu(desktop)
    assert not desktop.state.exists()


def test_commands(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    desktop = make_desktop(tmp_path)
    parser = cli.build_parser()
    assert cli.run(parser.parse_args([]), desktop) == 0
    assert "Tự động, đang dùng Đẹp" in capsys.readouterr().out
    cli.run(parser.parse_args(["toggle-game"]), desktop)
    assert desktop.choice == "game"
    cli.run(parser.parse_args(["toggle-game"]), desktop)
    assert desktop.choice == "auto"
    cli.run(parser.parse_args(["set", "saver"]), desktop)
    capsys.readouterr()
    cli.run(parser.parse_args(["waybar"]), desktop)
    shown = json.loads(capsys.readouterr().out)
    assert shown["class"] == "saver" and "Tiết kiệm pin" in shown["tooltip"]


def test_watch_needs_the_desktop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("HYPRLAND_INSTANCE_SIGNATURE", raising=False)
    desktop = make_desktop(tmp_path)
    assert cli.run(cli.build_parser().parse_args(["watch"]), desktop) == 1
    assert "desktop SenOS" in capsys.readouterr().err


def desktop_calls(monkeypatch: pytest.MonkeyPatch, state: Path) -> list[str]:
    library = lua_mock.load_library()
    if library is None:
        pytest.skip("Cần thư viện Lua 5.4")
    monkeypatch.setenv("XDG_STATE_HOME", str(state))
    calls = lua_mock.run_desktop_config(lua_mock.Lua(library), COMMON)
    return [call[1] for call in calls if call[0] == "config"]


@pytest.mark.parametrize("profile", list(policy.PROFILES))
def test_hyprland_reads_every_profile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, profile: str
) -> None:
    """The command and the Lua file agree on names and on where the file lives."""
    plain = desktop_calls(monkeypatch, tmp_path / "empty")
    desktop = make_desktop(tmp_path)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "user"))
    desktop.state = state_directory()
    desktop.select(profile)
    configs = desktop_calls(monkeypatch, tmp_path / "user")
    if profile == "beauty":
        assert configs == plain
        return
    assert len(configs) == len(plain) + 1
    extra = next(config for config in configs if config not in plain)
    assert "blur={enabled=false}" in extra
    assert ("animations={enabled=false}" in extra) == (profile in {"saver", "game"})
    assert ("vrr=2" in extra) == (profile == "game")
