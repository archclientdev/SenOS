"""Test doubles shared by the installer tests."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from pathlib import Path

from senos.common.runner import CommandError, LineSink, Result, Runner
from senos.installer.disks import GIB

Handler = Callable[[Sequence[str], str | None], Result]


def node(name: str, size: int = 500 * GIB, kind: str = "disk", **extra: object) -> dict:
    return {
        "name": name,
        "path": f"/dev/{name}",
        "size": size,
        "type": kind,
        "model": "Test Disk",
        "serial": f"SERIAL-{name}",
        "tran": "nvme",
        "rm": False,
        "ro": False,
        "mountpoints": [None],
        "fstype": None,
        "label": None,
        **extra,
    }


def lsblk(*nodes: dict) -> str:
    return json.dumps({"blockdevices": list(nodes)})


class FakeRunner(Runner):
    """Records commands instead of running them.

    ``replies`` maps a program name to output text or a handler. ``fail`` lists
    program names (or exact argument tuples) that exit with an error.
    """

    def __init__(
        self,
        replies: dict[str, str | Handler] | None = None,
        fail: Sequence[str | tuple[str, ...]] = (),
    ) -> None:
        self.replies = replies or {}
        self.fail = list(fail)
        self.calls: list[tuple[str, ...]] = []
        self.inputs: dict[tuple[str, ...], str] = {}

    def run(
        self,
        argv: Sequence[str],
        *,
        input_text: str | None = None,
        check: bool = True,
        on_line: LineSink | None = None,
        timeout: float | None = None,
    ) -> Result:
        call = tuple(argv)
        self.calls.append(call)
        if input_text is not None:
            self.inputs[call] = input_text
        if any(self.matches(entry, call) for entry in self.fail):
            if check:
                raise CommandError(call, 1, "giả lập lỗi")
            return Result(1, "", "giả lập lỗi")
        reply = self.replies.get(call[0], "")
        result = reply(call, input_text) if callable(reply) else Result(0, reply)
        if on_line:
            for line in result.stdout.splitlines():
                on_line(line)
        if check and not result.ok:
            raise CommandError(call, result.returncode, result.combined)
        return result

    @staticmethod
    def matches(entry: str | tuple[str, ...], call: tuple[str, ...]) -> bool:
        """A name matches the program itself or the program run inside a chroot."""
        if isinstance(entry, tuple):
            return entry == call
        return call[0] == entry or (call[0] == "arch-chroot" and call[2] == entry)

    def ran(self, program: str) -> list[tuple[str, ...]]:
        return [call for call in self.calls if call[0] == program]


def write(path: Path, text: str = "") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path
