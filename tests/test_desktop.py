"""Check the desktop configuration: Hyprland (Lua) and everything it starts."""

from __future__ import annotations

import json
import re
import shlex
from pathlib import Path

import pytest
from assemble_profile import parse_package_list

import lua_mock
from senos.android.cli import build_parser as android_parser
from senos.installer.cli import build_parser as installer_parser
from senos.mode.cli import build_parser as mode_parser

ROOT = Path(__file__).resolve().parents[1]
COMMON = ROOT / "rootfs/common"
SHARE = COMMON / "usr/share/senos"

# Which package provides each external program the desktop starts.
PROVIDERS = {
    "blueman-applet": "blueman",
    "blueman-manager": "blueman",
    "brightnessctl": "brightnessctl",
    "chromium": "chromium",
    "cliphist": "cliphist",
    "dbus-update-activation-environment": "base",
    "fastfetch": "fastfetch",
    "fcitx5": "fcitx5",
    "fuzzel": "fuzzel",
    "grim": "grim",
    "hypridle": "hypridle",
    "hyprctl": "hyprland",
    "hyprlock": "hyprlock",
    "kitty": "kitty",
    "loginctl": "base",
    "nm-applet": "network-manager-applet",
    "nm-connection-editor": "nm-connection-editor",
    "nmtui": "networkmanager",
    "notify-send": "libnotify",
    "pavucontrol": "pavucontrol",
    "playerctl": "playerctl",
    "slurp": "slurp",
    "start-hyprland": "hyprland",
    "swaybg": "swaybg",
    "swaync": "swaync",
    "swaync-client": "swaync",
    "systemctl": "base",
    "thunar": "thunar",
    "waybar": "waybar",
    "wl-copy": "wl-clipboard",
    "wl-paste": "wl-clipboard",
    "wpctl": "wireplumber",
    "xdg-user-dir": "xdg-user-dirs",
}


@pytest.fixture(scope="module")
def calls() -> list[list[str]]:
    library = lua_mock.load_library()
    if library is None:
        pytest.skip("Cần thư viện Lua 5.4 (gói liblua5.4-0)")
    return lua_mock.run_desktop_config(lua_mock.Lua(library), COMMON)


def listed_packages() -> set[str]:
    found: set[str] = set()
    for path in (ROOT / "packages").glob("*.list"):
        found.update(parse_package_list(path.read_text(encoding="utf-8")))
    return found


def commands_in_lua(calls: list[list[str]]) -> list[str]:
    commands = [call[1] for call in calls if call[0] == "exec_cmd"]
    for call in calls:
        match = re.fullmatch(r"exec_cmd\((.*)\)", call[2]) if call[0] == "bind" else None
        if match:
            commands.append(match.group(1))
    return commands


def commands_elsewhere() -> list[str]:
    waybar = json.loads((SHARE / "waybar/config.jsonc").read_text(encoding="utf-8"))
    commands = [
        value
        for bar in waybar
        for name, module in bar.items()
        # wlr/taskbar's "activate" and "close" are built-in actions, not programs.
        if isinstance(module, dict) and name != "wlr/taskbar"
        for key, value in module.items()
        if key.startswith(("on-click", "on-scroll", "exec"))
    ]
    swaync = json.loads((SHARE / "swaync/config.json").read_text(encoding="utf-8"))
    commands += [a["command"] for a in swaync["widget-config"]["buttons-grid"]["actions"]]
    for path in ROOT.glob("rootfs/*/usr/share/applications/*.desktop"):
        commands += re.findall(r"^Exec=(.+)$", path.read_text(encoding="utf-8"), re.M)
    idle = (SHARE / "hypr/hypridle.conf").read_text(encoding="utf-8")
    commands += re.findall(r"^\s*(?:\w+_cmd|on-\w+)\s*=\s*(.+)$", idle, re.M)
    return commands


def check_command(command: str, packages: set[str]) -> None:
    command = command.removeprefix("test -d /run/archiso && ")
    words = shlex.split(command)
    program = words[0]
    if program.startswith("senos-"):
        assert (COMMON / "usr/bin" / program).is_file(), program
        arguments = [word for word in words[1:] if word != "%f"]
        if program == "senos-android":
            android_parser().parse_args(arguments)
        elif program == "senos-install":
            installer_parser().parse_args(arguments)
        elif program == "senos-mode":
            mode_parser().parse_args(arguments)
    else:
        assert program in PROVIDERS, f"unknown program: {program}"
        assert PROVIDERS[program] in packages, f"{PROVIDERS[program]} missing for {program}"
    if program == "kitty" and "-e" in words:
        check_command(shlex.join(words[words.index("-e") + 1 :]), packages)


def test_every_started_program_is_installed(calls: list[list[str]]) -> None:
    commands = commands_in_lua(calls) + commands_elsewhere()
    assert len(commands) > 50
    packages = listed_packages()
    for command in commands:
        check_command(command, packages)


def test_programs_inside_scripts_are_installed() -> None:
    packages = listed_packages()
    for program, package in PROVIDERS.items():
        used = any(
            re.search(rf"(?<![\w-]){re.escape(program)}(?![\w-])", path.read_text("utf-8"))
            for path in (COMMON / "usr/bin").glob("senos-*")
        )
        if used:
            assert package in packages, f"{package} missing for {program}"


def test_key_bindings_are_unique(calls: list[list[str]]) -> None:
    keys = [call[1].replace(" ", "").lower() for call in calls if call[0] == "bind"]
    assert len(keys) > 60
    duplicates = {key for key in keys if keys.count(key) > 1}
    assert not duplicates


def test_documented_shortcuts_exist(calls: list[list[str]]) -> None:
    bound = {call[1].replace(" ", "").lower() for call in calls if call[0] == "bind"}
    aliases = {"enter": "return", "/": "slash", "chuộttrái": "mouse:272", "chuộtphải": "mouse:273"}
    checked = 0
    for line in (SHARE / "keys.txt").read_text(encoding="utf-8").splitlines():
        shortcut = re.split(r"\s{2,}", line)[0].replace(" ", "").lower()
        if not shortcut.startswith(("super+", "shift+", "alt+", "print")):
            continue
        if "mũitên" in shortcut or "1..0" in shortcut:
            shortcut = shortcut.replace("mũitên", "left").replace("1..0", "0")
        parts = [aliases.get(part, part) for part in shortcut.split("+")]
        assert "+".join(parts) in bound, line
        checked += 1
    assert checked >= 25


def test_animations_use_defined_curves(calls: list[list[str]]) -> None:
    curves = {call[1] for call in calls if call[0] == "curve"} | {"default"}
    for call in calls:
        if call[0] == "animation":
            curve = re.search(r"bezier=([A-Za-z]+)", call[1])
            assert curve and curve.group(1) in curves, call


def test_autostart_and_keyboard_default(calls: list[list[str]]) -> None:
    assert ["on", "hyprland.start"] in calls
    assert ["exec_cmd", "senos-session"] in calls
    assert any(call[0] == "config" and "kb_layout=us" in call[1] for call in calls)


def test_all_lua_files_compile() -> None:
    library = lua_mock.load_library()
    if library is None:
        pytest.skip("Cần thư viện Lua 5.4")
    lua = lua_mock.Lua(library)
    files = list(ROOT.glob("rootfs/**/*.lua"))
    assert len(files) >= 7
    for path in files:
        lua.run(path.read_text(encoding="utf-8"), execute=False)


def test_lua_check_detects_mistakes() -> None:
    library = lua_mock.load_library()
    if library is None:
        pytest.skip("Cần thư viện Lua 5.4")
    lua = lua_mock.Lua(library)
    with pytest.raises(ValueError):
        lua.run("local x = ", execute=False)
    broken = lua_mock.PRELUDE.replace(
        'assert(loadfile(root .. "/etc/skel/.config/hypr/hyprland.lua"))()', "hl.dsp.typo()"
    )
    with pytest.raises(ValueError, match="khong ton tai"):
        lua.run(broken, str(COMMON))
