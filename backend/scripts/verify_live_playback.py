"""Offline Chromium exercise for browser-side Live timing, with a synthetic mic and WebSocket."""
import json
from pathlib import Path
import shutil
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


STATIC = (Path(__file__).resolve().parents[1] / "static").resolve()


def exercise(browser, mobile):
    page = browser.new_page(viewport={"width": 390 if mobile else 1440, "height": 850},
                            is_mobile=mobile, has_touch=mobile, service_workers="block")
    page.set_default_timeout(7000)
    errors, actions = [], []
    page.on("pageerror", lambda exc: errors.append(str(exc)))

    def offline(route):
        url = urlsplit(route.request.url)
        if url.netloc != "localhost":
            return route.abort()
        if url.path == "/api/live/ticket":
            return route.fulfill(json={"ticket": "synthetic"})
        if url.path == "/":
            return route.fulfill(path=STATIC / "index.html")
        if url.path.startswith("/static/"):
            path = (STATIC / url.path[len("/static/"):]).resolve()
            if path.is_relative_to(STATIC) and path.is_file():
                return route.fulfill(path=path)
        route.fulfill(status=404, json={})

    def connected(ws):
        def receive(frame):
            action = json.loads(frame)["action"]
            actions.append(action)
            if action != "audio_stream_end":
                return
            if actions.count(action) == 2:
                ws.send(json.dumps({"type": "speech_blocked", "message": "refus"}))
            else:
                for data in ("AQI=", "AAAAAAAAAAAAAA==", "AAAAAAAAAAAAAA=="):
                    ws.send(json.dumps({"type": "audio_stream", "audio": data}))
            ws.send(json.dumps({"type": "turn_complete"}))

        ws.on_message(receive)
        ws.send(json.dumps({"type": "connected", "message": "simulation prête"}))

    page.route("**/*", offline)
    page.route_web_socket("**/*", connected)
    page.add_init_script("""
        window.webkitSpeechRecognition = window.SpeechRecognition = undefined;
        navigator.mediaDevices.getUserMedia = async () => {
            const ctx = new AudioContext();
            const output = ctx.createMediaStreamDestination();
            window.testTrack = output.stream.getAudioTracks()[0];
            window.pulse = () => {
                const oscillator = ctx.createOscillator();
                oscillator.connect(output);
                oscillator.start();
                oscillator.stop(ctx.currentTime + 0.3);
            };
            await ctx.resume();
            return output.stream;
        };
    """)
    page.goto("http://localhost/")
    page.locator("#tokenMobile" if mobile else "#token").fill("synthetic")
    page.evaluate("switchTab('media')")
    page.locator("#liveBtn").click()
    page.locator("#liveStatus").filter(has_text="simulation prête").wait_for()
    page.locator("#liveLatency").locator("..").locator("summary").click()
    for turn in (1, 2, 3):
        page.evaluate("window.pulse()")
        if turn == 2:
            page.locator("#liveStatus").filter(has_text="refus").wait_for()
        count = 2 if turn == 3 else 1
        page.locator("#liveLatency").filter(has_text=f"{count} tours mesurés").wait_for()
        assert actions.count("audio_stream_end") == turn
    assert "p95" in page.locator("#liveLatency").inner_text()
    page.locator("#liveBtn").click()
    assert page.evaluate("window.testTrack.readyState") == "ended"
    assert not errors, errors
    print("Chromium", page.viewport_size, "3 turns, 2 timed, 1 blocked, microphone released")
    page.close()


if __name__ == "__main__":
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=shutil.which("chromium"))
        try:
            exercise(browser, False)
            exercise(browser, True)
        finally:
            browser.close()
