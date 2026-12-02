"""Remember the chosen mode and apply it to the running desktop."""

from __future__ import annotations

import os
from collections.abc import Iterable, Mapping
from pathlib import Path

from senos.common.runner import CommandError, Result, Runner
from senos.mode import policy

WAYBAR_SIGNAL = 8  # matches "signal" of custom/mode in the Waybar config


def state_directory(environment: Mapping[str, str] = os.environ) -> Path:
    """Must stay in step with performance.lua, which reads the profile file."""
    base = environment.get("XDG_STATE_HOME") or f"{environment.get('HOME', '')}/.local/state"
    return Path(base) / "senos"


class Desktop:
    def __init__(self, runner: Runner, state: Path, root: Path = Path("/")) -> None:
        self.runner = runner
        self.state = state
        self.root = root

    def _read(self, name: str) -> str:
        try:
            return (self.state / name).read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError):
            return ""

    def _write(self, name: str, value: str) -> None:
        self.state.mkdir(parents=True, exist_ok=True)
        # Replace in one step: Hyprland may read the file at any moment.
        temporary = self.state / f".{name}.{os.getpid()}"
        temporary.write_text(f"{value}\n", encoding="utf-8")
        temporary.replace(self.state / name)

    def _try(self, *argv: str) -> Result | None:
        """Run a command whose absence or failure must not stop the others."""
        try:
            result = self.runner.run(argv, check=False, timeout=15)
        except CommandError:
            return None
        return result if result.ok else None

    @property
    def choice(self) -> str:
        value = self._read("mode")
        return value if value in policy.CHOICES else policy.AUTO

    @property
    def profile(self) -> str:
        value = self._read("profile")
        return value if value in policy.PROFILES else ""

    def wanted(self) -> str:
        """The profile that fits the choice and the machine right now."""
        return policy.resolve(self.choice, policy.detect(self.root))

    def select(self, choice: str) -> str:
        if choice not in policy.CHOICES:
            raise ValueError(choice)
        self._write("mode", choice)
        return self.refresh(force=True)[0]

    def refresh(self, *, force: bool = False, update_bar: bool = True) -> tuple[str, bool]:
        """Apply the profile that fits now. Return it and whether it changed."""
        wanted = self.wanted()
        changed = wanted != self.profile
        if changed:
            self._write("profile", wanted)
            self._try("hyprctl", "reload")
        # The power profile is only touched on a change or on request, so a
        # choice made in another tool survives ordinary battery updates.
        if changed or force:
            self._set_power(policy.PROFILES[wanted].power)
            if update_bar:
                self._try("pkill", f"-RTMIN+{WAYBAR_SIGNAL}", "-x", "waybar")
        return wanted, changed

    def _set_power(self, power: str) -> None:
        listed = self._try("powerprofilesctl", "list")
        if listed is None:
            return
        # Not every machine offers a performance profile.
        if f"{power}:" not in listed.stdout:
            power = "balanced"
        self._try("powerprofilesctl", "set", power)

    def announce(self, profile: str) -> None:
        info = policy.PROFILES[profile]
        title = f"Chế độ {info.label}"
        if self.choice == policy.AUTO:
            title += " (tự động)"
        self._try(
            "notify-send", "--app-name=SenOS", "--expire-time=3000",
            "--hint=string:x-canonical-private-synchronous:senos-mode", title, info.summary,
        )  # fmt: skip

    def compositor_alive(self) -> bool:
        return self._try("hyprctl", "version") is not None

    def watch(self, events: Iterable[str]) -> None:
        """Follow power events until the desktop goes away."""
        # At login Waybar is still starting, and a real-time signal would kill it
        # before it installs its handler. It computes the same profile itself.
        self.refresh(force=True, update_bar=False)
        for line in events:
            if "power_supply" not in line:
                continue
            if not self.compositor_alive():
                return
            profile, changed = self.refresh()
            if changed:
                self.announce(profile)
