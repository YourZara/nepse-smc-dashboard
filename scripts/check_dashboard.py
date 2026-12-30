"""Run with Python Playwright and Chromium after generating dashboard/data."""
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1] / "dashboard"


def check(browser, width):
    page = browser.new_page(viewport={"width": width, "height": 820})
    errors, delayed, attempts = [], [], []
    page.on("pageerror", lambda exc: errors.append(str(exc)))

    def serve(route):
        path = urlsplit(route.request.url).path.strip("/") or "index.html"
        if path.startswith("data/sym/") and not delayed:
            delayed.append(route)
        elif path == "data/backtest.json" and not attempts:
            attempts.append(path)
            route.fulfill(status=503)
        else:
            route.fulfill(path=ROOT / path)

    page.route("**/*", serve)
    page.set_default_timeout(5000)
    page.goto("http://dashboard.test/")
    page.wait_for_selector("tr[data-sym]")
    assert not attempts
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    rows = page.locator("tr[data-sym]")
    first, second = [rows.nth(i).get_attribute("data-sym") for i in range(2)]
    page.evaluate("""() => {
      const load = loadSymbol;
      loadSymbol = sym => window.firstLoad = load(sym);
      window.restoreLoader = () => { loadSymbol = load; };
    }""")
    with page.expect_request("**/sym/*.json"):
        rows.first.press("Enter")
    page.wait_for_selector("#drawer.open")
    page.evaluate("restoreLoader()")
    page.evaluate("sym => openSymbol(sym)", second)
    page.wait_for_selector("#detail-chart svg")
    with page.expect_request_finished():
        delayed[0].fulfill(json={"bar_count": -1, "bars": []})
    page.evaluate("firstLoad")
    assert page.evaluate("state.detail.bar_count > 0")
    assert page.locator("#drawer-sym").inner_text() == second
    assert page.locator("#detail-chart svg").count()
    page.keyboard.press("Escape")
    page.wait_for_selector("#drawer[inert]", state="attached")
    assert page.evaluate("document.activeElement.dataset.sym") == first
    page.locator('[data-tab="backtest"]').click()
    page.locator("#retry-backtest").click()
    page.wait_for_selector("#backtest-content table")
    page.locator('[data-tab="history"]').click()
    page.wait_for_selector("#history-chart svg")
    assert not errors, errors
    page.close()
    print(f"{width}px passed")


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        for width in (1440, 375):
            check(browser, width)
        browser.close()
