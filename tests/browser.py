"""Run with Playwright against an isolated local app with integrations disabled."""
import os
import shutil
from playwright.sync_api import sync_playwright

def exercise(browser, width):
    p = browser.new_page(viewport={"width": width, "height": 860})
    p.set_default_timeout(3000)
    errors = []
    p.on("pageerror", lambda error: errors.append(str(error)))
    p.on("console", lambda msg: errors.append(msg.text) if "Content Security Policy" in msg.text else None)
    p.goto("http://127.0.0.1:" + os.environ.get("PORT", "31591"), wait_until="networkidle", timeout=30000)
    q = p.locator
    def nav(name):
        p.click(".nav-item[data-page=" + name + "]")
        assert q("#page-" + name).is_visible()
        assert p.evaluate("document.documentElement.scrollWidth <= innerWidth"), name

    assert q(".nav-item:visible").count() == 6
    assert q("#dash-opps .list-item").count() == 0
    assert "غير مهيأ" in p.inner_text("#api-status")
    for name in ("opportunities", "notifications", "tariffs", "settings", "search", "dashboard"):
        nav(name)
    p.check("#examples")
    q("#dash-opps button").first.click()
    assert "290110" in p.inner_text("#opp-detail")
    p.fill("#opp-search", "080410")
    assert q("#opp-list button").count() == 1
    p.click("#opp-list button")
    assert "080410" in p.inner_text("#opp-detail")
    p.click("#opp-detail button")
    assert "المشغّل" in p.inner_text("#opp-detail .ai-output")
    p.fill("#opp-search", "")
    p.select_option("#opp-country", "الصين")
    p.select_option("#opp-priority", "حرج")
    assert q("#opp-list button").count() == 1
    nav("tariffs")
    assert q("#tariff-full-body tr").count() == 8
    nav("search")
    p.fill("#s-to", "2025-01-01")
    p.click("#page-search button")
    p.wait_for_function("document.querySelector('#search-results').textContent.includes('غير متاحة')")
    nav("settings")
    q("#storage-status").get_by_text("تخزين مؤقت فقط").wait_for()
    assert q("#series-fetch").is_disabled()
    p.fill("#operator", "browser-test")
    p.wait_for_function("document.querySelector('#operation').options.length === 26")
    p.select_option("#operation", "qrs/qrs")
    p.fill('input[name=product_codes]', "080410")
    p.route("**/api/wto/lookup", lambda r: r.fulfill(json={
        "payload":{"results":[{"code":"080410","title":"<b>fixture</b>"}]},
        "parameters":{"endpoint":"https://api.wto.org/qrs/qrs"}}))
    p.click("#lookup-submit")
    q("#lookup-table").get_by_text("<b>fixture</b>").wait_for()
    assert q("#lookup-table b").count() == 0
    assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
    # Browser-only fixtures. No provider request is sent.
    records = [dict(title='Title "A" <b>text</b>', symbol="N"+str(i), member="Member",
                    type="SPS" if i%2 else "TBT", date="", status="مفتوح للتعليق",
                    docs=[{"name":"source", "url":"https://www.wto.org/"}],
                    products=[], saudiMatch=[]) for i in range(121)]
    def cached(route):
        start = 100 if "page=2" in route.request.url else 0
        route.fulfill(json=dict(notifications=records[start:start+100], pages=2, cached_at=None))
    p.route("**/api/notifications?*", cached)
    p.route("**/api/analyze*", lambda r: r.fulfill(json={"analysis":"<b>review</b>"}))
    p.route("**/api/wto/live-search?*", lambda r: r.fulfill(json=dict(notifications=records[:1],total=1)))
    p.uncheck("#examples")
    nav("dashboard")
    q("#dash-notifs button").first.click()
    assert "<b>text</b>" in p.inner_text("#notif-detail")
    assert q("#notif-detail a").count() == 1
    p.click("#notif-next")
    assert "2/7" in p.inner_text("#notif-page-info")
    p.click("#notif-prev")
    p.select_option("#notif-type", "TBT")
    p.select_option("#notif-status", "open")
    p.fill("#notif-member", "Member")
    p.fill("#notif-search", "N120")
    assert q("#notif-list button").count() == 1
    p.click("#notif-list button")
    assert "N120" in p.inner_text("#notif-detail")
    p.click("#notif-detail button")
    q("#notif-detail .ai-output").get_by_text("<b>review</b>").wait_for()
    nav("search")
    p.click("#page-search button")
    p.click("#search-results .list-item")
    assert "N0" in p.inner_text("#notif-detail")
    p.check("#examples")
    nav("dashboard")
    q("#dash-opps button").first.click()
    p.click("#opp-detail button")
    q("#opp-detail .ai-output").get_by_text("<b>review</b>").wait_for()
    assert not errors, errors
    p.close()
    print(width, "passed")

with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
    for width in (1440, 768, 390):
        exercise(browser, width)
    browser.close()
