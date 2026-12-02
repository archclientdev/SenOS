"""Desktop notifications that never get in the way."""

from __future__ import annotations

from senos.common.runner import Runner


def notify(runner: Runner, title: str, body: str, *, key: str = "senos") -> None:
    """Show a notification, replacing the previous one with the same ``key``."""
    runner.run(
        ("notify-send", "--app-name=SenOS", "--expire-time=10000",
         f"--hint=string:x-canonical-private-synchronous:{key}", title, body),
        check=False,
        timeout=15,
    )  # fmt: skip
