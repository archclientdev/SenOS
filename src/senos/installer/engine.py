"""Execute a plan and publish progress that any user interface can follow."""

from __future__ import annotations

import os
import re
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, TextIO

from senos.installer.actions import Context
from senos.installer.plan import Step

MAX_LOG_LINES = 3000
_PACMAN_PROGRESS = re.compile(r"\(\s*(\d+)/(\d+)\)\s+(?:installing|upgrading|reinstalling)\b")


class Progress:
    """Thread-safe record of how far the installation has come."""

    def __init__(self, listener: Callable[[str], None] | None = None) -> None:
        self._lock = threading.Lock()
        self._listener = listener
        self._lines: list[str] = []
        self._first_line = 0
        self._steps: list[dict[str, str]] = []
        self._weights: list[int] = []
        self._current = -1
        self._fraction = 0.0
        self.phase = "idle"
        self.error = ""

    def begin(self, steps: Sequence[Step]) -> None:
        with self._lock:
            self._steps = [{"id": s.id, "title": s.title, "status": "pending"} for s in steps]
            self._weights = [s.weight for s in steps]
            self._lines, self._first_line = [], 0
            self._current, self._fraction = -1, 0.0
            self.phase, self.error = "running", ""

    def start_step(self, index: int) -> None:
        with self._lock:
            self._current, self._fraction = index, 0.0
            self._steps[index]["status"] = "running"

    def set_fraction(self, fraction: float) -> None:
        with self._lock:
            self._fraction = max(self._fraction, min(fraction, 1.0))

    def finish_step(self) -> None:
        with self._lock:
            self._steps[self._current]["status"] = "done"
            self._fraction = 1.0

    def log(self, line: str) -> None:
        with self._lock:
            self._lines.append(line)
            overflow = len(self._lines) - MAX_LOG_LINES
            if overflow > 0:
                del self._lines[:overflow]
                self._first_line += overflow
        if self._listener:
            self._listener(line)

    def succeed(self) -> None:
        with self._lock:
            self.phase = "done"

    def fail(self, message: str) -> None:
        with self._lock:
            if 0 <= self._current < len(self._steps):
                self._steps[self._current]["status"] = "failed"
            self.phase, self.error = "failed", message

    def _percent(self) -> int:
        if self.phase == "done":
            return 100
        total = sum(self._weights)
        if not total or self._current < 0:
            return 0
        done = float(sum(self._weights[: self._current]))
        done += self._weights[self._current] * self._fraction
        return min(int(done * 100 / total), 99)

    def snapshot(self, since: int = 0) -> dict[str, Any]:
        with self._lock:
            start = max(since - self._first_line, 0)
            return {
                "phase": self.phase,
                "error": self.error,
                "percent": self._percent(),
                "steps": [dict(step) for step in self._steps],
                "log": self._lines[start:],
                "next": self._first_line + len(self._lines),
            }


class Engine:
    def __init__(
        self,
        steps: Sequence[Step],
        context: Context,
        progress: Progress,
        *,
        dry_run: bool = False,
        delay: float = 0.0,
        log_path: Path | None = None,
        secrets: Sequence[str] = (),
    ) -> None:
        self.steps = list(steps)
        self.context = context
        self.progress = progress
        self.dry_run = dry_run
        self.delay = delay
        self.log_path = log_path
        self._secrets = [secret for secret in secrets if secret]
        self._log: TextIO | None = None

    def run(self) -> bool:
        """Run every step. Returns ``True`` on success and never raises."""
        self.progress.begin(self.steps)
        try:
            self._open_log()
            previous_umask = os.umask(0o022)
            try:
                for index, step in enumerate(self.steps):
                    self._run_step(index, step)
            finally:
                os.umask(previous_umask)
        except Exception as exc:  # every failure must reach the user interface
            message = self._redact(str(exc) or type(exc).__name__)
            self._emit(f"LỖI: {message}")
            self._cleanup()
            self.progress.fail(message)
            return False
        else:
            self._emit("Cài đặt hoàn tất.")
            self.progress.succeed()
            return True
        finally:
            if self._log:
                self._log.close()
                self._log = None

    def _open_log(self) -> None:
        if self.log_path is None or self.dry_run:
            return
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(self.log_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        self._log = os.fdopen(descriptor, "w", encoding="utf-8", buffering=1)

    def _redact(self, line: str) -> str:
        for secret in self._secrets:
            line = line.replace(secret, "********")
        return line

    def _emit(self, line: str) -> None:
        line = self._redact(line)
        if self._log:
            self._log.write(line + "\n")
        self.progress.log(line)

    def _on_output(self, line: str) -> None:
        self._emit(line)
        match = _PACMAN_PROGRESS.search(line)
        if match and int(match.group(2)):
            # Downloading takes the first part of the step, installing the rest.
            self.progress.set_fraction(0.45 + 0.5 * int(match.group(1)) / int(match.group(2)))

    def _run_step(self, index: int, step: Step) -> None:
        self.progress.start_step(index)
        self._emit(f"== {step.title}")
        for position, action in enumerate(step.actions):
            self._emit(action.describe())
            if self.dry_run:
                time.sleep(self.delay)
                self.progress.set_fraction((position + 1) / len(step.actions))
                continue
            try:
                action.execute(self.context, self._on_output)
            except Exception as exc:
                if not action.optional:
                    raise
                self._emit(f"Bỏ qua bước phụ không thành công: {exc}")
        self.progress.finish_step()

    def _cleanup(self) -> None:
        if self.dry_run:
            return
        try:
            self.context.runner.run(("umount", "-R", str(self.context.target)), check=False)
        except Exception as exc:  # cleanup problems must not hide the real error
            self._emit(f"Không gỡ được phân vùng đích: {exc}")
