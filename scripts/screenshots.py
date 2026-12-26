"""Capture the README screenshots from a running app (http://127.0.0.1:8000).

Needs `pip install playwright` and a Chromium. Resets the demo data.
"""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

BASE = "http://127.0.0.1:8000"
OUT = Path(__file__).resolve().parents[1] / "docs" / "screenshots"
SIZES = {"desktop": (1440, 1000), "mobile": (390, 844)}


def walk(page: Page, size: str) -> None:
    def shot(name: str) -> None:
        page.mouse.move(0, 0)
        page.wait_for_timeout(400)
        page.screenshot(path=OUT / f"{size}-{name}.png")

    def press(name: str) -> None:
        page.get_by_role("button", name=name, exact=True).first.click()

    page.request.post(f"{BASE}/api/demo/reset")
    page.goto(BASE)
    page.wait_for_selector(".figures", timeout=60_000)
    shot("overview")
    page.goto(f"{BASE}/#/run")
    press("Open request")
    press("Delete only the source")
    page.wait_for_selector(".probe-columns")
    shot("probes-source-only")
    page.goto(f"{BASE}/#/lineage")
    page.wait_for_selector(".graph")
    page.locator(".graph-panel").scroll_into_view_if_needed()
    page.evaluate("window.scrollTo(0, document.querySelector('.graph-area').offsetTop - 90)")
    shot("lineage")
    page.goto(f"{BASE}/#/run")
    press("Build the deletion plan")
    press("Run the plan")
    page.wait_for_timeout(3000)
    shot("run")
    page.get_by_role("button", name="Probe again").click(timeout=30_000)
    page.wait_for_selector(".figures dd.ok")
    shot("probes-verified")
    page.goto(f"{BASE}/#/certificate")
    press("Issue the certificate")
    press("Verify this certificate")
    page.wait_for_selector(".check")
    shot("certificate")
    for name in ("evaluation", "briefing", "architecture"):
        page.goto(f"{BASE}/#/{name}")
        page.wait_for_selector("h1")
        shot(name)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    chromium = sys.argv[1] if len(sys.argv) > 1 else None
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chromium)
        for size, (width, height) in SIZES.items():
            page = browser.new_page(viewport={"width": width, "height": height})
            walk(page, size)
            page.close()
        browser.close()
