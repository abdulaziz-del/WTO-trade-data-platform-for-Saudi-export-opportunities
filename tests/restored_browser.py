"""Check a restored test database with the external services switched off."""
import os
import shutil
from playwright.sync_api import sync_playwright

with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
    page = browser.new_page(viewport={"width":390, "height":844})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_default_timeout(4000)
    page.goto("http://127.0.0.1:" + os.environ["PORT"], wait_until="networkidle", timeout=30000)
    page.locator("#api-status").get_by_text("بيانات قديمة").wait_for()
    assert "10.00%" in page.inner_text("#export-values")
    page.click("#dash-notifs button")
    page.get_by_text("سجل الإصدارات والمصدر").click()
    page.locator("#notif-detail summary").first.wait_for()
    assert page.locator("#notif-detail summary").count() == 3
    page.click(".nav-item[data-page=settings]")
    page.locator("#series-data").get_by_text("TEST", exact=True).wait_for()
    assert page.locator("#source-runs tr").count() > 0
    assert "PostgreSQL" in page.inner_text("#storage-status")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not errors, errors
    browser.close()
    print("Restored database, notification versions and source dashboard passed")
