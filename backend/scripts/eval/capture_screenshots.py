"""Capture all 8 visual-QA screenshots via Playwright against the running frontend."""
from pathlib import Path
from playwright.sync_api import sync_playwright

REPO_ROOT = Path(__file__).resolve().parents[3]
ANALYSIS_ID = "b0784cb0-1b69-4102-aae0-bd7ff861c341"
URL = f"http://localhost:3000/analysis/{ANALYSIS_ID}?timeframe=all"
OUT_DIR = REPO_ROOT / "docs" / "screenshots"
OUT_DIR.mkdir(parents=True, exist_ok=True)

TARGET_ADDR = "0x098b716b8aaf21512996dc57eb0615e2383e2f96"
EULER_ADDR = "0xb66cd966670d962c227b3eaba30a872dbfb995db"
BINANCE_ADDR = "0x4976a4a02f38326660d17bf34b431dc6e2eb2327"


def wait_stable(page, ms=700):
    page.wait_for_timeout(ms)


def hover_node_by_addr(page, addr_prefix: str):
    canvas = page.locator("canvas").first
    box = canvas.bounding_box()
    assert box is not None, "Canvas not found"
    # Find matching permanent label element to get exact projected sphere coordinates
    loc = page.locator(f'[data-label-node^="{addr_prefix}"]').first
    sx = float(loc.get_attribute("data-sx") or "0")
    sy = float(loc.get_attribute("data-sy") or "0")
    assert sx > 0 and sy > 0, f"Invalid screen coords for {addr_prefix}: ({sx}, {sy})"
    page.mouse.move(box["x"] + sx, box["y"] + sy, steps=5)
    wait_stable(page, 600)
    return sx, sy


def move_mouse_away(page):
    page.mouse.move(10, 10)
    wait_stable(page, 400)


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path="/usr/bin/google-chrome",
            headless=True,
            args=[
                "--use-gl=angle",
                "--use-angle=swiftshader",
                "--enable-webgl",
                "--ignore-gpu-blocklist",
            ],
        )
        context = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        page = context.new_page()

        console_errors = []
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda err: console_errors.append(str(err)))

        print(f"Navigating to {URL} ...", flush=True)
        page.goto(URL, wait_until="networkidle", timeout=60000)
        page.wait_for_selector("canvas", timeout=30000)
        page.wait_for_selector('[data-testid="graph-legend"]', timeout=20000)
        wait_stable(page, 1400)

        # Ensure Radial + Key entities
        if page.locator('[data-testid="btn-radial"]').is_visible():
            page.locator('[data-testid="btn-radial"]').click()
        if page.locator('[data-testid="btn-key-entities"]').is_visible():
            page.locator('[data-testid="btn-key-entities"]').click()
        wait_stable(page, 900)

        header_key = page.locator('[data-testid="header-node-count"]').inner_text()
        print("Header (Key entities):", header_key, flush=True)

        # 1. radial-key-entities & radial-labels (showing fixed direct-below label placement)
        move_mouse_away(page)
        page.screenshot(path=str(OUT_DIR / "radial-key-entities.png"))
        page.screenshot(path=str(OUT_DIR / "radial-labels.png"))
        print("Saved radial-key-entities.png and radial-labels.png", flush=True)

        # 2. hover-target
        sx, sy = hover_node_by_addr(page, TARGET_ADDR[:12])
        tt_vis = page.locator('[data-testid="node-tooltip"]').is_visible()
        print(f"hover-target at ({sx:.0f}, {sy:.0f}), tooltip visible={tt_vis}", flush=True)
        page.screenshot(path=str(OUT_DIR / "hover-target.png"))
        print("Saved hover-target.png", flush=True)

        # 3. hover-euler-node
        sx, sy = hover_node_by_addr(page, EULER_ADDR[:12])
        tt_vis = page.locator('[data-testid="node-tooltip"]').is_visible()
        print(f"hover-euler-node at ({sx:.0f}, {sy:.0f}), tooltip visible={tt_vis}", flush=True)
        page.screenshot(path=str(OUT_DIR / "hover-euler-node.png"))
        print("Saved hover-euler-node.png", flush=True)

        # 4. hover-binance
        sx, sy = hover_node_by_addr(page, BINANCE_ADDR[:12])
        tt_vis = page.locator('[data-testid="node-tooltip"]').is_visible()
        print(f"hover-binance at ({sx:.0f}, {sy:.0f}), tooltip visible={tt_vis}", flush=True)
        page.screenshot(path=str(OUT_DIR / "hover-binance.png"))
        print("Saved hover-binance.png", flush=True)

        move_mouse_away(page)

        # 5. radial-all
        page.locator('[data-testid="btn-all-entities"]').click()
        wait_stable(page, 1000)
        header_all = page.locator('[data-testid="header-node-count"]').inner_text()
        print("Header (All):", header_all, flush=True)
        page.screenshot(path=str(OUT_DIR / "radial-all.png"))
        print("Saved radial-all.png", flush=True)

        # 6. force-all
        page.locator('[data-testid="btn-force"]').click()
        wait_stable(page, 1200)
        page.screenshot(path=str(OUT_DIR / "force-all.png"))
        print("Saved force-all.png", flush=True)

        # 7. path
        page.locator('[data-testid="btn-path"]').click()
        wait_stable(page, 1000)
        header_path = page.locator('[data-testid="header-node-count"]').inner_text()
        edge_lbl = page.locator('[data-testid="path-edge-label"]').inner_text() if page.locator('[data-testid="path-edge-label"]').is_visible() else "MISSING"
        cap_lbl = page.locator('[data-testid="path-caption"]').inner_text() if page.locator('[data-testid="path-caption"]').is_visible() else "MISSING"
        print("Header (Path):", header_path, flush=True)
        print("Path edge label:", edge_lbl, flush=True)
        print("Path caption:", cap_lbl, flush=True)
        page.screenshot(path=str(OUT_DIR / "path.png"))
        print("Saved path.png", flush=True)

        # 8. 2yr-window (Full Radial on 2yr timeframe)
        page.locator('[data-testid="btn-full"]').click()
        wait_stable(page, 400)
        page.locator('[data-testid="btn-radial"]').click()
        wait_stable(page, 400)
        page.locator('[data-testid="tf-2yr"]').click()
        wait_stable(page, 1000)
        header_2yr = page.locator('[data-testid="header-node-count"]').inner_text()
        print("Header (2yr):", header_2yr, flush=True)
        page.screenshot(path=str(OUT_DIR / "2yr-window.png"))
        print("Saved 2yr-window.png", flush=True)

        if console_errors:
            print("CONSOLE ERRORS:", console_errors, flush=True)
        else:
            print("Zero console/page errors!", flush=True)

        browser.close()


if __name__ == "__main__":
    main()
