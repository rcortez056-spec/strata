"""Headless-browser check on REAL data: starts `python -m strata serve`, drives the page, saves screenshots."""
import subprocess, sys, time, urllib.request
from playwright.sync_api import sync_playwright

REPOS = sys.argv[1:]
port = 8765
srv = subprocess.Popen([sys.executable, "-m", "strata", "serve", *REPOS, "--port", str(port), "--no-open"])
errors = []
try:
    for _ in range(50):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/data.json"); break
        except Exception:
            time.sleep(0.2)
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        pg = b.new_page(viewport={"width": 1320, "height": 900})
        pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(f"http://127.0.0.1:{port}/")
        pg.wait_for_selector(".fact", timeout=8000)
        pg.wait_for_timeout(400)
        print("FACTS:", pg.inner_text("#facts").replace("\n", " | "))
        pg.screenshot(path="/tmp/s_all.png")
        # hover a band and click it
        box = pg.locator("#cv").bounding_box()
        pg.mouse.move(box["x"] + box["width"] * 0.9, box["y"] + box["height"] * 0.5)
        pg.wait_for_timeout(200)
        print("TIP:", pg.inner_text("#tip") if pg.locator("#tip").is_visible() else "(none)")
        pg.mouse.click(box["x"] + box["width"] * 0.9, box["y"] + box["height"] * 0.5)
        pg.wait_for_timeout(200)
        print("PANEL after click:", pg.inner_text("#panel")[:300].replace("\n", " | "))
        pg.screenshot(path="/tmp/s_click.png")
        # activity metric
        pg.select_option("#metric", "activity"); pg.wait_for_timeout(300)
        pg.screenshot(path="/tmp/s_activity.png")
        pg.select_option("#metric", "size")
        # switch to the longest-history repo
        pg.select_option("#mode", "localgraph-core"); pg.wait_for_timeout(300)
        print("FACTS repo:", pg.inner_text("#facts").replace("\n", " | "))
        pg.mouse.click(box["x"] + box["width"] * 0.8, box["y"] + box["height"] * 0.5); pg.wait_for_timeout(200)
        print("LAYER PANEL:", pg.inner_text("#panel")[:420].replace("\n", " | "))
        pg.screenshot(path="/tmp/s_repo.png")
        # time-lapse
        pg.select_option("#mode", "all"); pg.wait_for_timeout(200)
        pg.click("#play"); pg.wait_for_timeout(3200)
        print("CLOCK mid-play:", pg.inner_text("#clock"))
        pg.screenshot(path="/tmp/s_play.png")
        pg.wait_for_timeout(7000)
        print("PLAY BUTTON after:", pg.inner_text("#play"))
        # single-day repo should show the empty message, not crash
        pg.select_option("#mode", "truth-engine-immutable-ledger"); pg.wait_for_timeout(300)
        print("EMPTY visible:", pg.locator("#empty").is_visible())
        b.close()
finally:
    srv.terminate()
print("console errors:", errors)
sys.exit(1 if errors else 0)
