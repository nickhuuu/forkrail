"""Optional browser acceptance tests for the offline report (no remote pages).

Run from the repository root: python -m tests.browser_smoke
Use FORKRAIL_CHROMIUM=/path/to/chrome to select an existing test binary.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright


def cli(*args, code=0):
    result = subprocess.run(
        [sys.executable, "-m", "forkrail", *args],
        check=False,
        capture_output=True,
        encoding="utf-8",
    )
    if result.returncode != code:
        raise AssertionError((result.returncode, result.stderr))


def download(page, target):
    with page.expect_download() as pending:
        page.locator(target).click()
    return json.loads(pending.value.path().read_text(encoding="utf-8"))


def ensure(condition, detail):
    if not condition:
        raise AssertionError(detail)


def check_width(page):
    ensure(
        page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"),
        "page has horizontal overflow",
    )


def exercise(browser, width: int, path: Path, lock: dict, evidence: dict) -> None:
    context = browser.new_context(viewport={"width": width, "height": 850}, offline=True)
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("request", lambda req: errors.append(req.url) if req.url.startswith("http") else None)
    page.set_default_timeout(4000)
    page.goto(path.as_uri())
    check_width(page)
    ensure(page.locator(".decision h2").inner_text() == "拦截发布", "wrong holdout decision")
    ensure("第 4 步" in page.locator(".insight").inner_text(), "incorrect first difference")
    if width <= 870:
        ensure(page.locator(".mobile-stamp").is_visible(), "missing synthetic notice")
    page.locator('[data-detail="label"]').click()
    ensure("H01.3" in page.locator(".event-info").inner_text(), "label missing")
    page.locator('[data-collapse="switch"]').click()
    page.locator('[data-detail="b0"]').click()
    ensure("search_rules" in page.locator(".event-info").inner_text(), "tool call hidden")
    ensure(download(page, "#export") == evidence, "UI/CLI report differs")
    page.locator('[data-case="H02"]').click()
    ensure("H02" in page.locator(".detail .panel-top").inner_text(), "selection failed")
    page.locator('.heading [data-split="tune"]').click()
    ensure(page.locator(".decision h2").inner_text() == "通过初筛", "tuning winner blocked")
    page.locator('[data-knob="retries"]').select_option("2")
    ensure(page.locator(".decision h2").inner_text() == "证据不足", "missing call not blocked")
    page.locator('[data-filter="risk"]').click()
    ensure("T09" in page.locator(".detail .panel-top").inner_text(), "missing sample")
    ensure("—" in page.locator(".metric .big").nth(1).inner_text(), "partial cost reported")
    check_width(page)
    page.locator(".info-block button").click()
    ensure(page.locator(".decision h2").inner_text() == "通过初筛", "repair not applied")
    page.locator('nav [data-page="search"]').click()
    check_width(page)
    ensure(download(page, '[data-download="lock"]') == lock, "UI/CLI lock differs")
    page.locator('[data-table="all"]').click()
    ensure(page.locator("tbody tr").count() == 72, "missing profile")
    page.locator("tbody tr button").first.click()
    ensure(page.locator(".tuning").is_visible(), "strategy table link failed")
    page.locator('nav [data-page="guide"]').click()
    ensure("python -m forkrail" in page.locator(".guide").first.inner_text(), "guide unavailable")
    check_width(page)
    ensure(not errors, errors)
    context.close()
    print(f"OK · offline Chromium at {width}px · report + lock match CLI")


def main() -> None:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        path, pick, result = root / "report.html", root / "pick.json", root / "result.json"
        cli("build", "--out", path)
        cli("search", "--out", pick)
        cli("verify", pick, "--out", result, code=1)
        lock = json.loads(pick.read_text(encoding="utf-8"))
        evidence = json.loads(result.read_text(encoding="utf-8"))
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True, executable_path=os.environ.get("FORKRAIL_CHROMIUM")
            )
            try:
                for width in (1440, 820, 390, 320):
                    exercise(browser, width, path, lock, evidence)
            finally:
                browser.close()


if __name__ == "__main__":
    main()
