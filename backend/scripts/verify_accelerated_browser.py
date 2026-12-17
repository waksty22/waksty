"""Loopback Chrome exercise with a synthetic camera, microphone and provider."""

import shutil
import socket
import sys
import tempfile
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace

import uvicorn
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accelerated_recipe_api import create_recipe_app
from accelerated_recipe_environment import build_environment
from accelerated_recipe_workspace import initialize_workspace

MEDIA = """
window.tracks = [];
navigator.mediaDevices.getUserMedia = async constraints => {
    let media;
    if (constraints.video) {
        const c = document.createElement('canvas');
        c.width = c.height = 240;
        const g = c.getContext('2d');
        function draw() {
            g.fillStyle='white'; g.fillRect(0,0,240,240);
            g.fillStyle='black'; g.fillRect(80,60,80,120);
        }
        draw();
        setInterval(draw,100);
        media=c.captureStream(10);
    } else {
        const ctx=new AudioContext(), out=ctx.createMediaStreamDestination();
        window.pulse = async (ms=350) => {
            await ctx.resume();
            const wave=ctx.createOscillator();
            wave.connect(out); wave.start(); wave.stop(ctx.currentTime+ms/1000);
        };
        media=out.stream;
    }
    tracks.push(...media.getTracks());
    return media;
};
"""


def exercise(browser, url, token, mobile):
    page = browser.new_page(
        viewport={"width": 390 if mobile else 1280, "height": 820},
        is_mobile=mobile,
        has_touch=mobile,
    )
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on(
        "request",
        lambda r: (
            errors.append("Unexpected remote request")
            if not r.url.startswith(url)
            else None
        ),
    )
    page.add_init_script(MEDIA)
    page.set_default_timeout(6000)
    page.goto(url)
    assert page.locator("#login img").evaluate("img=>img.naturalWidth>0")
    page.fill("#token", "invalid")
    page.press("#token", "Enter")
    expect(page.locator("#login-status")).to_contain_text("impossible")

    def login():
        page.fill("#token", token)
        page.press("#token", "Enter")
        expect(page.locator("main")).to_be_visible()

    login()
    history = page.locator("#conversation")
    if not mobile:
        expect(page.locator("#message")).to_be_focused()
        page.fill("#message", "Bonjour")
        page.press("#message", "Enter")
        expect(history).to_contain_text("Salut")
        page.fill("#message", "zibou désigne un jeu")
        page.click('[data-open="teaching"]')
        expect(page.locator("#meaning")).to_have_value("un jeu")
        page.check("#confirmed")
        page.click("#teach")
        expect(history).to_contain_text("J’ai retenu")
        page.click('[data-open="memory"]')
        page.click("#knowledge button")
        page.fill("#meaning", "un trésor")
        page.check("#confirmed")
        page.click("#teach")
        expect(history).to_contain_text("Je me corrige")
        page.reload()
        login()
        expect(history).to_contain_text("un trésor")
    else:
        page.fill("#message", "Que veut dire zibou ?")
        page.click("#submit")
        expect(history.locator("p").last).to_contain_text("désigne un trésor")
        page.click('[data-open="vision"]')
        page.click("#camera-start")
        expect(page.locator("video")).to_have_js_property("videoWidth", 240)
        page.fill("#visual-word", "zibou")
        page.check("#visual-confirmed")
        page.click("#camera-teach")
        expect(page.locator("#camera-result")).to_contain_text("Silhouette enseignée")
        page.click("#camera-recall")
        expect(page.locator("#camera-result")).to_contain_text("Ressemblance")
        page.click('[data-open="voice"]')
        page.check("#stream-consent")
        page.click("#start-stream")
        status = page.locator("#stream-status")
        for i in [2, 1]:
            expect(status).to_contain_text(f"{i} tour")
            if i == 2:
                page.click("#share-photo")
                expect(status).to_contain_text("Photo prête")
            page.evaluate("pulse()")
            expect(history).to_contain_text(f"Réponse {3 - i}")
        expect(status).to_contain_text("Plafond atteint")
        assert "lecture programmée" in page.text_content("#timings")
        print(page.text_content("#timings"))
        page.click("#camera-stop")
        page.click("#identity summary")
        page.click("#enroll")
        expect(page.locator("#identity-status")).to_contain_text("accords")
        page.select_option("#modality", "voice")
        for action, result in [("enroll", "enregistré"), ("verify", "Ressemblance")]:
            page.check("#supervisor")
            page.check("#participant")
            page.click("#" + action)
            expect(page.locator("#identity-status")).to_contain_text("maintenant")
            page.evaluate("pulse(1800)")
            expect(page.locator("#identity-status")).to_contain_text(result)
        page.click("#revoke")
        expect(page.locator("#identity-status")).to_contain_text("révoqué")
        assert page.evaluate("tracks.every(t=>t.readyState==='ended')")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not errors, errors
    page.click("#logout")
    expect(page.locator("#login")).to_be_visible()
    page.close()


def run(root):
    calls, memories, events = [], [], []

    class Session:
        async def send_realtime_input(self, **frame):
            events.extend(frame)

        async def receive(self):
            calls.append(1)
            content = SimpleNamespace(
                interrupted=False,
                turn_complete=True,
                input_transcription=SimpleNamespace(text="zibou ?"),
                output_transcription=SimpleNamespace(text=f"Réponse {len(calls)}"),
            )
            yield SimpleNamespace(data=bytes(4800), server_content=content)

    @asynccontextmanager
    async def connect(ctx):
        memories.append(ctx)
        yield Session()

    initialize_workspace(root)
    env = build_environment(root, {})
    env["CHAPPIE_PROFILE"] = "ultra_intelligent_recipe"
    app = create_recipe_app(env, None, stream=connect, live_turn_limit=2, identity=True)
    with socket.socket() as sock, sync_playwright() as pw:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}/recipe"
        server = uvicorn.Server(
            uvicorn.Config(app, access_log=False, log_level="error")
        )
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            browser = pw.chromium.launch(
                executable_path=shutil.which("chromium")
                or shutil.which("google-chrome")
            )
            for mobile in [False, True]:
                exercise(browser, url, env["CHAPPIE_API_TOKEN"], mobile)
            browser.close()
        finally:
            server.should_exit = True
            thread.join(5)
    assert len(memories) == 1 and len(calls) == 2 and events.count("video") == 1
    assert memories[0]["personal_definitions"] == [
        {"word": "zibou", "meaning": "un trésor"}
    ]
    assert memories[0]["personal_visual_labels"] == ["zibou"]
    print(
        "OK · desktop + mobile viewport, shared history, correction, camera, two simulated Live turns, voice consent"
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        run(Path(root) / "recipe")
