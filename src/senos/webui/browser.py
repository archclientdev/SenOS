"""Open an app window without exposing the session token to other processes."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path

BROWSERS = ("chromium", "chromium-browser", "google-chrome-stable", "brave")


def find_browser(which: Callable[[str], str | None] = shutil.which) -> str | None:
    for name in BROWSERS:
        path = which(name)
        if path:
            return path
    return None


def runtime_dir() -> Path:
    """A private directory for this user, preferably in memory."""
    base = os.environ.get("XDG_RUNTIME_DIR")
    if base and Path(base).is_dir():
        directory = Path(base) / "senos"
        directory.mkdir(mode=0o700, exist_ok=True)
        return directory
    return Path(tempfile.mkdtemp(prefix="senos-"))


def write_bootstrap(directory: Path, url: str, token: str) -> Path:
    """Create a redirect page readable only by the current user.

    Command lines are visible to every process, so the token travels in this
    file instead of in the browser's arguments.
    """
    target = json.dumps(f"{url}#token={token}").replace("<", "\\u003c")
    page = (
        '<!doctype html><meta charset="utf-8"><title>SenOS</title>'
        f"<script>location.replace({target})</script>\n"
    )
    descriptor, name = tempfile.mkstemp(prefix="open-", suffix=".html", dir=directory)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(page)
    return Path(name)


def browser_command(browser: str, page: Path, profile: Path, app_id: str) -> list[str]:
    return [
        browser,
        f"--app={page.as_uri()}",
        f"--user-data-dir={profile}",
        f"--class={app_id}",
        "--no-first-run",
        "--no-default-browser-check",
        "--password-store=basic",
        "--disable-sync",
        "--ozone-platform-hint=auto",
        "--enable-wayland-ime",
        "--window-size=1060,720",
    ]


def show_window(url: str, token: str, app_id: str) -> int:
    """Open the app and block until its window is closed."""
    browser = find_browser()
    directory = runtime_dir()
    page = write_bootstrap(directory, url, token)
    try:
        if browser is None:
            print(f"Không tìm thấy Chromium. Hãy mở tệp này bằng trình duyệt: {page}")
            input("Nhấn Enter khi đã xong... ")
            return 1
        # A fresh profile guarantees a dedicated process, so this call really
        # blocks until the window closes.
        profile = Path(tempfile.mkdtemp(prefix=f"web-{app_id}-", dir=directory))
        try:
            command = browser_command(browser, page, profile, app_id)
            return subprocess.run(command, check=False).returncode
        finally:
            shutil.rmtree(profile, ignore_errors=True)
    finally:
        page.unlink(missing_ok=True)
