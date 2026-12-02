#!/usr/bin/env python3
"""Drive both SenOS app windows in a real browser and save screenshots.

This is an end-to-end test (it fails on any wrong behaviour or JavaScript
error) and also produces the images in ``docs/images``. It needs Playwright:

    pip install playwright && playwright install chromium
    python3 scripts/ui_walkthrough.py --out docs/images
"""

from __future__ import annotations

import argparse
import io
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from playwright.sync_api import Page, expect, sync_playwright  # noqa: E402

import apk_factory  # noqa: E402
from senos.installer.service import InstallerService  # noqa: E402
from senos.installer.web import create_app as installer_app  # noqa: E402
from senos.pkg.install import Outcome  # noqa: E402
from senos.pkg.web import PackageService  # noqa: E402
from senos.pkg.web import create_app as package_app  # noqa: E402
from senos.webui.server import WebApp  # noqa: E402


def start(app: WebApp) -> str:
    threading.Thread(target=app.serve, kwargs={"exit_when_idle": False}, daemon=True).start()
    return f"{app.url}#token={app.token}"


def watch(page: Page, problems: list[str]) -> None:
    page.on("pageerror", lambda error: problems.append(f"JavaScript: {error}"))

    def console(message: object) -> None:
        text = message.text  # type: ignore[attr-defined]
        # Chromium logs every non-2xx reply; 422 is how the form reports mistakes.
        if message.type == "error" and "status of 422" not in text:  # type: ignore[attr-defined]
            problems.append(f"Console: {text}")

    page.on("console", console)


def installer_flow(page: Page, out: Path) -> None:
    service = InstallerService(demo=True, demo_delay=0.12)
    app = installer_app(service)
    page.goto(start(app))
    next_button = page.locator("#next")
    expect(page.locator("#checks li")).to_have_count(8)
    assert "token" not in page.url, "the token must be removed from the address"
    page.screenshot(path=out / "installer-1-checks.png")

    next_button.click()
    expect(page.locator(".disk")).to_have_count(3)
    expect(next_button).to_be_disabled()
    expect(page.locator(".disk.blocked input")).to_be_disabled()
    page.locator(".disk").first.click()
    expect(next_button).to_be_enabled()
    page.screenshot(path=out / "installer-2-disk.png")

    next_button.click()
    next_button.click()  # empty form: the server must point at the mistakes
    expect(page.locator('[data-error="username"]')).not_to_be_empty()
    expect(page.locator('[data-error="password"]')).not_to_be_empty()
    page.fill('[name="full_name"]', "Nguyễn Văn Sen")
    page.fill('[name="username"]', "sen")
    page.fill('[name="password"]', "matkhau-123")
    page.fill('[name="password_again"]', "khac-nhau")
    next_button.click()
    expect(page.locator('[data-error="password_again"]')).not_to_be_empty()
    page.fill('[name="password_again"]', "matkhau-123")
    page.screenshot(path=out / "installer-3-account.png")

    next_button.click()
    expect(page.locator("#expected")).to_have_text("CAI SENOS nvme0n1")
    expect(next_button).to_be_disabled()
    page.fill("#phrase", "cai senos nvme0n1")
    expect(next_button).to_be_disabled()
    assert "matkhau-123" not in page.locator("#commands").inner_text()
    page.fill("#phrase", "CAI SENOS nvme0n1")
    expect(next_button).to_be_enabled()
    time.sleep(0.4)
    page.screenshot(path=out / "installer-4-confirm.png")

    next_button.click()
    expect(page.locator("#progress-title")).to_have_text("Đang cài SenOS")
    # (wait_for_function would need eval, which the app's security policy forbids)
    deadline = time.monotonic() + 30
    while int(page.locator("#percent").inner_text().rstrip("%")) < 15:
        assert time.monotonic() < deadline, "progress does not advance"
        time.sleep(0.2)
    time.sleep(1.0)
    page.screenshot(path=out / "installer-5-progress.png")
    expect(page.locator("#progress-title")).to_have_text("SenOS đã sẵn sàng", timeout=60_000)
    expect(page.locator("#percent")).to_have_text("100%")
    time.sleep(1.1)  # let the lotus finish opening
    page.screenshot(path=out / "installer-6-done.png")
    next_button.click()
    expect(page.locator("#hint")).to_contain_text("không khởi động lại")

    page.set_viewport_size({"width": 420, "height": 780})
    page.reload()
    expect(page.locator("#progress-title")).to_have_text("SenOS đã sẵn sàng")
    overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
    assert overflow <= 0, f"horizontal overflow of {overflow}px on a narrow window"
    app.server.shutdown()


class _SlowInstaller:
    """Stands in for Waydroid, which is not available while testing the window."""

    def install(self, _info: object, on_status: object) -> Outcome:
        for percent, message in ((20, "Đang giải nén..."), (65, "Android đang cài ứng dụng...")):
            on_status(message, percent)  # type: ignore[operator]
            time.sleep(0.8)
        return Outcome(True, "Đã cài ứng dụng vào Android.")


def sample_icon() -> bytes:
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (192, 192), "#f5d06f")
    draw = ImageDraw.Draw(image)
    draw.ellipse((36, 36, 156, 156), fill="#0d3236")
    draw.polygon([(78, 66), (78, 126), (130, 96)], fill="#f891b4")
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def package_flow(page: Page, out: Path, workdir: Path) -> None:
    bundle = apk_factory.make_bundle(
        workdir / "trinh-phat-mau.xapk",
        "vn.senos.player",
        label="Trình phát mẫu",
        icon=sample_icon(),
        obb="main.12.vn.senos.player.obb",
        padding=3_400_000,
        splits=("config.arm64_v8a", "config.vi", "config.xxhdpi"),
        permissions=(
            "android.permission.INTERNET",
            "android.permission.CAMERA",
            "android.permission.RECORD_AUDIO",
        ),
    )
    service = PackageService(bundle, _SlowInstaller())  # type: ignore[arg-type]
    app = package_app(service)
    page.set_viewport_size({"width": 620, "height": 760})
    page.goto(start(app))
    expect(page.locator("#label")).to_have_text("Trình phát mẫu")
    expect(page.locator("#warnings")).to_contain_text("ARM")
    page.locator("#permission-title").click()
    expect(page.locator("#permissions li")).to_have_count(3)
    page.screenshot(path=out / "package-1-confirm.png")
    page.locator("#install").click()
    expect(page.locator("#message")).to_have_text("Đã cài ứng dụng vào Android.", timeout=20_000)
    expect(page.locator("#launch")).to_be_visible()
    page.screenshot(path=out / "package-2-done.png")
    app.server.shutdown()

    broken = workdir / "hong.apk"
    broken.write_bytes(b"not a zip file")
    bad = package_app(PackageService(broken, _SlowInstaller()))  # type: ignore[arg-type]
    page.goto(start(bad))
    expect(page.locator("#problem-text")).to_contain_text("hỏng")
    expect(page.locator("#install")).to_be_hidden()
    bad.server.shutdown()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "images")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    problems: list[str] = []
    with sync_playwright() as playwright, tempfile.TemporaryDirectory() as temporary:
        browser = playwright.chromium.launch()
        for flow in ("installer", "package"):
            context = browser.new_context(viewport={"width": 1060, "height": 720})
            page = context.new_page()
            watch(page, problems)
            if flow == "installer":
                installer_flow(page, args.out)
            else:
                package_flow(page, args.out, Path(temporary))
            context.close()
        browser.close()
    for problem in problems:
        print(problem, file=sys.stderr)
    print("Giao diện: ĐẠT" if not problems else "Giao diện: CÓ LỖI")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
