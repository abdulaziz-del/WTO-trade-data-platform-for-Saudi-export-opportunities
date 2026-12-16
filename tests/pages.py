"""Exercise the public edition at its project path or on a deployed URL."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import os
import shutil
import threading
from playwright.sync_api import sync_playwright

root = Path(os.getenv("PAGES_ROOT", ".")).resolve()
url = os.getenv("PAGES_URL")
if not url:
    server = ThreadingHTTPServer(("127.0.0.1",0),partial(SimpleHTTPRequestHandler,directory=str(root.parent)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/{root.name}/"

with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
    for width in (390,768,1440):
        page = browser.new_page(viewport={"width":width, "height":880})
        errors = []
        page.on("pageerror",lambda e: errors.append(str(e)))
        page.on("response",lambda r: errors.append(r.url) if r.status >= 400 or "/api/" in r.url else None)
        page.goto(url,wait_until="networkidle")
        assert not errors, errors
        assert page.locator("#annual .metric").count() == 3
        assert page.locator("#market-results tr").count() > 0
        page.select_option("#un-country","156")
        assert page.locator("#un-rows tr").count() == 1
        page.select_option("#market-country","356")
        page.select_option("#market-product","MACH")
        page.select_option("#market-mode","all")
        page.click("#market-results button",timeout=4000)
        assert "الهند" in page.inner_text("#market-detail")
        page.select_option("#year","2024")
        assert page.locator("#rates tr").count() == 7
        assert not page.locator('input[type=password]').count()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        print(width,"passed",page.inner_text("#annual"))
        page.close()
    browser.close()
