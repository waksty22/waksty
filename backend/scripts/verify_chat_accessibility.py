"""Offline keyboard and accessibility-tree exercise in real Chromium.

All HTTP traffic is intercepted. No device, voice engine or screen reader
is exercised. Requires Playwright and a local Chromium executable.
"""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import shutil
from urllib.parse import urlsplit


STATIC = (Path(__file__).resolve().parents[1] / "static").resolve()


class ManualExercise(BaseHTTPRequestHandler):
    """Loopback-only manual retry exercise with no database or provider."""
    def log_message(self, *args):
        pass

    def send_content(self, code, kind, body):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Permissions-Policy", "microphone=(), camera=(), geolocation=()")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                         "style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def valid_host(self):
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

    def do_GET(self):
        if not self.valid_host():
            return self.send_error(403)
        if self.path == "/":
            self.server.retry = False
            content = (STATIC / "index.html").read_bytes()
            content = content.replace(b"<body>", b"<body><script>Object.defineProperty(window,"
                                      b"'speechSynthesis',{value:{speak(){},cancel(){}}})</script>")
            return self.send_content(200, "text/html; charset=utf-8", content)
        if self.path.startswith("/static/"):
            path = (STATIC / self.path[len("/static/"):]).resolve()
            if path.is_relative_to(STATIC) and path.is_file() and path.suffix in (".js", ".png"):
                kind = "text/javascript" if path.suffix == ".js" else "image/png"
                return self.send_content(200, kind, path.read_bytes())
        self.send_error(404)

    def do_POST(self):
        if (not self.valid_host() or self.path != "/api/chat" or
                self.headers.get("Origin") != f"http://127.0.0.1:{self.server.server_port}"):
            return self.send_error(403)
        # Discard the body and never echo, store or log user input.
        size = self.headers.get("Content-Length", "")
        if not size.isdecimal() or len(size) > 5 or int(size) > 16384:
            return self.send_error(413)
        self.rfile.read(int(size))
        if not getattr(self.server, "retry", False):
            self.server.retry = True
            return self.send_content(503, "application/json", '{"detail":"Erreur de recette simulée"}'.encode())
        self.send_content(200, "application/json", '{"reply":"Bien reçu"}'.encode())


def exercise(browser, width, height, mobile, origin):
    page = browser.new_page(viewport={"width": width, "height": height}, is_mobile=mobile,
                            has_touch=mobile, reduced_motion="reduce", service_workers="block")
    sent, errors = [], []

    def offline(route):
        url = urlsplit(route.request.url)
        if url.netloc != urlsplit(origin).netloc:
            return route.abort()
        if url.path == "/api/chat":
            sent.append(route.request.post_data_json["message"])
        route.continue_()

    page.route("**/*", offline)
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.set_default_timeout(5000)
    page.goto(origin)
    page.locator("#tokenMobile" if mobile else "#token").fill("synthetic")
    page.locator("""button[onclick="switchTab('chat')"]""").press("Enter")
    active = lambda: page.evaluate("document.activeElement.id")
    assert active() == "pageTitle"
    page.keyboard.press("Tab")
    assert active() == "chatHistory"
    page.keyboard.press("Tab")
    text = page.get_by_role("textbox", name="Message à Chappie")
    assert active() == "msg" and text.count() == 1
    text.fill("Une ligne")
    page.keyboard.press("Enter")
    page.keyboard.type("Suite")
    page.keyboard.press("Tab")
    assert active() == "sendBtn"
    page.keyboard.press("Enter")
    page.locator("#out").filter(has_text="Erreur de recette simulée").wait_for()
    assert text.input_value() == "Une ligne\nSuite"
    assert active() == "msg", (width, "focus after failed send", active())
    # Read the browser's accessibility tree rather than only testing HTML attributes.
    session = page.context.new_cdp_session(page)
    nodes = session.send("Accessibility.getFullAXTree")["nodes"]
    assert any(node["role"]["value"] == "log" and node["name"]["value"] == "Conversation écrite"
               for node in nodes)
    error = next(node for node in nodes if node["role"]["value"] == "StaticText"
                 and "Erreur de recette simulée" in node["name"]["value"])
    status = next(node for node in nodes if node["nodeId"] == error["parentId"])
    assert status["role"]["value"] == "status"
    assert any(p["name"] == "live" and p["value"]["value"] == "polite"
               for p in status.get("properties", []))
    page.keyboard.press("Control+Enter")
    page.get_by_role("log").get_by_text("Chappie : Bien reçu").wait_for()
    assert active() == "msg" and not text.input_value()
    assert sent == ["Une ligne\nSuite"] * 2 and not errors
    assert page.evaluate("document.querySelector('main').scrollWidth <= document.querySelector('main').clientWidth")
    page.close()
    print(width, height, "keyboard, failure, draft, retry, accessibility tree OK")


if __name__ == "__main__":
    import threading
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manual", action="store_true", help="Recette humaine locale, saisies fictives seulement")
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", 0), ManualExercise) as server:
        origin = f"http://127.0.0.1:{server.server_port}"
        if args.manual:
            print("Interface locale simulée. Ne saisir ni jeton réel ni donnée personnelle.", origin, flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
        else:
            from playwright.sync_api import sync_playwright
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(executable_path=shutil.which("chromium"), headless=True,
                                                 args=["--disable-background-networking"])
                    for dimensions in ((1440, 900, False), (390, 844, True), (320, 568, True), (844, 390, True)):
                        exercise(browser, *dimensions, origin)
                    browser.close()
            finally:
                server.shutdown()
                worker.join(2)
