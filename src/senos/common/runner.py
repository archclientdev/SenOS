"""One narrow interface for running external programs.

Everything that touches the system goes through :class:`Runner`, so tests can
replace it with a fake and no command is ever built as a shell string.
"""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

LineSink = Callable[[str], None]


@dataclass(frozen=True)
class Result:
    """Outcome of a finished command."""

    returncode: int
    stdout: str = ""
    stderr: str = ""

    @property
    def ok(self) -> bool:
        return self.returncode == 0

    @property
    def combined(self) -> str:
        return "\n".join(part for part in (self.stdout, self.stderr) if part)


class CommandError(RuntimeError):
    """A command failed, was missing or timed out."""

    def __init__(self, argv: Sequence[str], returncode: int, output: str = "") -> None:
        self.argv = tuple(argv)
        self.returncode = returncode
        self.output = output
        detail = output.strip().splitlines()[-1] if output.strip() else ""
        message = f"{shlex.join(self.argv)} (mã lỗi {returncode})"
        super().__init__(f"{message}: {detail}" if detail else message)


class Runner:
    """Run commands without a shell and with a predictable locale."""

    def run(
        self,
        argv: Sequence[str],
        *,
        input_text: str | None = None,
        check: bool = True,
        on_line: LineSink | None = None,
        timeout: float | None = None,
    ) -> Result:
        """Run ``argv`` and return its result.

        With ``on_line`` the output is streamed line by line (stderr merged into
        stdout). Without ``input_text`` the child gets no standard input, so a
        program that unexpectedly prompts fails instead of hanging.
        """
        env = {**os.environ, "LC_ALL": "C.UTF-8", "LANG": "C.UTF-8"}
        try:
            if on_line is None:
                result = self._capture(argv, input_text, timeout, env)
            else:
                result = self._stream(argv, input_text, timeout, env, on_line)
        except FileNotFoundError as exc:
            raise CommandError(argv, 127, f"không tìm thấy chương trình: {exc.filename}") from exc
        except PermissionError as exc:
            # An unreadable directory in PATH makes a missing program look forbidden.
            if shutil.which(argv[0]) is None and not Path(argv[0]).exists():
                message = f"không tìm thấy chương trình: {argv[0]}"
                raise CommandError(argv, 127, message) from exc
            raise CommandError(argv, 126, f"không có quyền chạy: {exc.filename}") from exc
        except subprocess.TimeoutExpired as exc:
            raise CommandError(argv, 124, f"quá thời gian chờ {exc.timeout:g} giây") from exc
        if check and not result.ok:
            raise CommandError(argv, result.returncode, result.combined)
        return result

    @staticmethod
    def _capture(
        argv: Sequence[str],
        input_text: str | None,
        timeout: float | None,
        env: dict[str, str],
    ) -> Result:
        completed = subprocess.run(
            list(argv),
            input=input_text,
            stdin=subprocess.DEVNULL if input_text is None else None,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
            env=env,
            check=False,
        )
        return Result(completed.returncode, completed.stdout, completed.stderr)

    @staticmethod
    def _stream(
        argv: Sequence[str],
        input_text: str | None,
        timeout: float | None,
        env: dict[str, str],
        on_line: LineSink,
    ) -> Result:
        process = subprocess.Popen(
            list(argv),
            stdin=subprocess.DEVNULL if input_text is None else subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            env=env,
        )
        timed_out = threading.Event()

        def _expire() -> None:
            timed_out.set()
            process.kill()

        timer = threading.Timer(timeout, _expire) if timeout else None
        if timer:
            timer.start()
        lines: list[str] = []
        try:
            if input_text is not None and process.stdin is not None:
                process.stdin.write(input_text)
                process.stdin.close()
            assert process.stdout is not None
            for raw in process.stdout:
                line = raw.rstrip("\n")
                lines.append(line)
                del lines[:-200]  # only the tail is useful in error reports
                on_line(line)
            returncode = process.wait()
        except BaseException:
            process.kill()
            process.wait()
            raise
        finally:
            if timer:
                timer.cancel()
            if process.stdout:
                process.stdout.close()
        if timed_out.is_set():
            raise subprocess.TimeoutExpired(list(argv), timeout or 0)
        return Result(returncode, "\n".join(lines))
