"""Optional actual-browser I3 acceptance, without API calls or production data.

Install Playwright in a test environment, then install its Chromium browser.
This intentionally runs separately from CI: the online check downloads the
external GLB (about 104 MB at the time of validation).
"""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import threading
from urllib.parse import urlsplit


class StaticHandler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/":
            self.path = "/static/index.html"
        if not self.path.startswith("/static/"):
            self.send_error(404)
            return
        super().do_GET()

    def log_message(self, *_):
        pass


def desktop(browser, url):
    page = browser.new_page(viewport={"width": 1440, "height": 960}, reduced_motion="reduce")
    requests = []
    statuses = []
    page.on("request", lambda r: requests.append(r.url) if "model.glb" in r.url else None)
    page.on("response", lambda r: statuses.append(r.status) if "model.glb" in r.url else None)
    page.goto(url, wait_until="domcontentloaded", timeout=60000)
    assert page.evaluate("!!document.createElement('canvas').getContext('webgl2')")
    page.wait_for_timeout(3000)
    assert not requests
    model = page.locator("#chappieModelMain")
    assert model.get_attribute("src") is None
    page.get_by_role("button", name="Voir Chappie en 3D").click()
    page.wait_for_function("document.querySelector('#chappieModelMain').loaded===true", timeout=120000)
    page.wait_for_function(
        "!document.querySelector('#chappieModelMain').hidden && "
        "document.querySelector('#modelFallback').hidden", timeout=15000
    )
    assert requests and 200 in statuses
    assert model.is_visible()
    model.scroll_into_view_if_needed()
    box = model.bounding_box()
    assert box is not None
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    before = page.evaluate("document.querySelector('#chappieModelMain').getCameraOrbit().theta")
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 110, y + 10, steps=12)
    page.mouse.up()
    page.wait_for_function(
        "(before)=>Math.abs(document.querySelector('#chappieModelMain').getCameraOrbit().theta-before)>0.3",
        arg=before, timeout=10000,
    )
    turned = page.evaluate("document.querySelector('#chappieModelMain').getCameraOrbit().theta")
    page.locator("#modelControls button").first.click()
    after = page.evaluate("document.querySelector('#chappieModelMain').getCameraOrbit().theta")
    assert abs(after) < 0.01
    page.locator("#modelRotation").click()
    assert page.evaluate("document.querySelector('#chappieModelMain').autoRotate")
    page.locator("#modelRotation").click()
    assert not page.evaluate("document.querySelector('#chappieModelMain').autoRotate")
    print(f"WebGL2, external model HTTP {statuses}, home GLB requests=0, camera radians "
          f"{before:.3f} -> {turned:.3f} -> {after:.3f}, rotation controls OK", flush=True)


def offline_mobile(browser, url):
    page = browser.new_page(
        viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, reduced_motion="reduce"
    )
    page.route("https://**/*", lambda route: route.abort())
    page.goto(url, wait_until="domcontentloaded", timeout=60000)
    page.get_by_role("button", name="Voir Chappie en 3D").click()
    page.wait_for_function(
        "!document.querySelector('#modelFallback').hidden && "
        "document.querySelector('#modelFallback').naturalWidth>0", timeout=35000
    )
    assert page.locator("#modelFallback").is_visible()
    assert page.locator("#chappieModelMain").is_hidden()
    assert all(page.locator("#modelControls button").nth(i).is_disabled() for i in range(3))
    print("Offline 390px: local portrait decoded and visible; all 3D controls disabled", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium-executable")
    parser.add_argument("--software-webgl", action="store_true")
    parser.add_argument("--proxy-from-env", action="store_true")
    parser.add_argument("--browser-home")
    args = parser.parse_args()
    from playwright.sync_api import sync_playwright

    root = Path(__file__).resolve().parents[1]
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(StaticHandler, directory=root))
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    launch = {}
    if args.chromium_executable:
        launch["executable_path"] = args.chromium_executable
    if args.software_webgl:
        launch["args"] = [
            "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
            "--ignore-gpu-blocklist",
        ]
    if args.browser_home:
        launch["env"] = {**os.environ, "HOME": str(Path(args.browser_home).resolve())}
    if args.proxy_from_env:
        proxy = urlsplit(os.environ["HTTPS_PROXY"])
        launch["proxy"] = {
            "server": f"{proxy.scheme}://{proxy.hostname}:{proxy.port}",
            "bypass": "127.0.0.1,localhost",
        }
        if proxy.username:
            launch["proxy"]["username"] = proxy.username
        if proxy.password:
            launch["proxy"]["password"] = proxy.password
    try:
        with sync_playwright() as pw:
            # Separate browser lifetimes prevent background timer throttling
            # from making the fallback check dependent on another open page.
            for check in (desktop, offline_mobile):
                browser = pw.chromium.launch(headless=True, **launch)
                try:
                    print(f"Chromium {browser.version} — {check.__name__}", flush=True)
                    check(browser, f"http://127.0.0.1:{server.server_port}/")
                finally:
                    browser.close()
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
