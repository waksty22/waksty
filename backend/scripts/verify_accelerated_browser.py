"""Loopback Chrome exercise with a synthetic camera, microphone and provider."""

import shutil
import socket
import json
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

VOICE_LESSON = "Ça s’appelle un farôli. Il sert de lanterne ambrée."

MEDIA = """
window.tracks = [];
navigator.mediaDevices.getUserMedia = async constraints => {
    let media;
    if (constraints.video) {
        const c = document.createElement('canvas');
        c.width = c.height = 240;
        const g = c.getContext('2d');
        function draw() {
            if (window.volunteer) {
                const picture = g.createImageData(240,240);
                const gray = atob(window.volunteer);
                for (let i=0;i<gray.length;i++) {
                    picture.data.fill(gray.charCodeAt(i),4*i,4*i+3);
                    picture.data[4*i+3]=255;
                }
                g.putImageData(picture,0,0);
                return;
            }
            g.fillStyle='white'; g.fillRect(0,0,240,240);
            g.fillStyle='black';
            if (window.recipeAngle) {
                g.save(); g.translate(120,120); g.rotate(window.recipeAngle);
                g.fillRect(-70,-12,120,54); g.fillRect(-70,-50,36,50); g.restore();
            } else if (window.recipeTriangle) {
                g.beginPath(); g.moveTo(120,50); g.lineTo(50,190); g.lineTo(190,190); g.fill();
            } else g.fillRect(80,60,80,120);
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
        window.vowel = async () => {
            await ctx.resume();
            for(const frequency of [125,375,500,1250,1625,2250]) {
                const wave=ctx.createOscillator(), gain=ctx.createGain();
                gain.gain.value=.09;
                wave.frequency.value=frequency;
                wave.connect(gain); gain.connect(out); wave.start();
                wave.stop(ctx.currentTime+1.8);
            }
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
    errors, frames, completions, written_posts = [], [], [], []

    def watch(ws):
        ws.on("framesent", lambda item: frames.append(item))

        def record(item):
            if isinstance(item, str):
                payload = json.loads(item)
                if payload.get("type") == "complete":
                    completions.append(payload)

        ws.on("framereceived", record)

    page.on("websocket", watch)
    page.on("request", lambda r: written_posts.append(r.post_data_json) if r.url.endswith("/recipe/chat") else None)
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
    page.add_init_script("""window.voiceSockets=[];
      window.WebSocket=class extends WebSocket {
        constructor(...args){ super(...args); window.voiceSockets.push(this); }
      };
      window.simulatedDrop=()=>{
        const socket=window.voiceSockets.at(-1), handler=socket.onclose;
        socket.onclose=null; socket.close();
        handler(new CloseEvent('close',{code:1006}));
      };""")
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
        page.get_by_text("Outils d’apprentissage", exact=True).click()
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
        page.click("#validation summary")
        expect(page.locator("#check")).to_be_visible()
        expect(page.locator("#scenario option")).to_have_count(37)
        for number in range(1, 37):
            page.select_option("#scenario", str(number))
            expect(page.locator("#protocol")).to_contain_text("À relever")
            expect(page.locator("#outcome")).to_have_value("")
        expect(page.locator("#campaign-summary")).to_contain_text("36 sans verdict")
        page.select_option("#scenario", "29")
        page.click("#launch-test")
        expect(page.locator("#tone-name")).to_be_visible()
        expect(page.locator("#tone-consent")).not_to_be_checked()
        page.click("#return-test")
        expect(page.locator("#device")).to_be_focused()
        page.select_option("#scenario", "17")
        expect(page.locator("#check")).to_have_value("G1")
        page.click("#pass")
        expect(page.locator("#outcome")).to_have_value("observed")
        page.click("#fail")
        expect(page.locator("#outcome")).to_have_value("wrong")
        page.fill("#trial-note", "Observation synthétique sans contenu")
        page.select_option("#device", "Android")
        page.click("#record-check")
        expect(page.locator("#attempts")).to_contain_text("Essai 17")
        expect(page.locator("#attempts")).to_contain_text("Observation synthétique sans contenu")
        expect(page.locator("#campaign-summary")).to_contain_text("1 en échec")
        expect(page.locator("#launch-test")).to_have_text("Refaire cet essai")
        page.click("#disposition summary")
        page.fill("#event-name","Éclat synthétique")
        page.fill("#consequence","La surface scintille")
        page.check("#approve-event")
        page.click("#causal button")
        expect(page.locator("#affect")).to_contain_text("curiosité")
        page.select_option("#stage", "I")
        page.select_option("#check", "I1")
        page.select_option("#device", "Windows")
        page.select_option("#outcome", "interface")
        page.click("#record-check")
        expect(page.locator("#attempts")).to_contain_text("Test humain échoué")
        page.reload()
        login()
        page.click("#validation summary")
        page.select_option("#stage", "I")
        expect(page.locator("#attempts")).to_contain_text("Commande ou annonce inaccessible")
        with page.expect_download() as downloaded:
            page.click("#download-checks")
        exported = downloaded.value.path().read_text(encoding="utf-8")
        assert "Éclat synthétique" not in exported and '"scenario": 17' in exported
        assert token not in exported and "un trésor" not in exported
        assert "Observation synthétique sans contenu" not in exported
        page.check("#include-notes")
        with page.expect_download() as annotated:
            page.click("#download-checks")
        assert "Observation synthétique sans contenu" in annotated.value.path().read_text(encoding="utf-8")
        expect(page.locator("#include-notes")).not_to_be_checked()
        page.reload()
        page.check("#immediate")
        login()
        page.fill("#message", "Mélune désigne une poche cousue")
        page.click("#submit")
        expect(history.locator("p").last).to_contain_text("J’ai retenu")
        assert written_posts[-1]["immediate"]
        page.fill("#message", "Les jalons : orvi, telio, remna.")
        page.click("#submit")
        expect(history.locator("p").last).to_contain_text("dans cet ordre")
    else:
        def say_by_text(message, expected):
            page.fill("#message", message)
            page.click("#submit")
            expect(history.locator("p").last).to_contain_text(expected)

        say_by_text("Quel est ton surnom ?", "pas encore donné de surnom")
        say_by_text("Salut garde en mémoire que tu t'appelle Néri", "je confirme")
        say_by_text("Je te le dit. Tu t'appelle Néri", "je confirme")
        say_by_text("Je confirme", "J’ai retenu « Néri »")
        say_by_text("Comment je m'appelle ?", "Comment t’appelles-tu")
        say_by_text("Eloan", "je confirme")
        say_by_text("Non", "ne change aucun prénom")
        say_by_text("Comment je m'appelle ?", "Comment t’appelles-tu")
        say_by_text("Eloan", "je confirme")
        say_by_text("Je confirme", "ton prénom est « Eloan »")
        say_by_text("Solan je viens de te le dire. Garde en mémoire que je m'appelle solan", "je confirme")
        say_by_text("Je confirme", "ton prénom est « Solan »")
        say_by_text("Salut Chappie je suis Malo ton créateur", "comme ton prénom")
        say_by_text("Je confirme", "ton prénom est « Malo »")
        say_by_text("Je suis fatigué", "Je ne le sais pas encore")
        page.reload()
        login()
        say_by_text("Comment tu t’appelles ?", "surnom « Néri »")
        say_by_text("Et moi ?", "prénom est « Malo »")
        say_by_text("Et toi ?", "Néri")
        say_by_text("Quel est le premier jalon ?", "orvi")
        say_by_text("Et après ?", "telio")
        page.fill("#message", "Que veut dire zibou ?")
        page.click("#submit")
        expect(history.locator("p").last).to_contain_text("désigne un trésor")
        page.get_by_text("Outils d’apprentissage", exact=True).click()
        page.click('[data-open="vision"]')
        page.click("#camera-start")
        expect(page.locator("video")).to_have_js_property("videoWidth", 240)
        page.click("#camera-send")
        expect(page.locator("#camera-result")).to_contain_text("Image analysée")
        page.fill("#visual-word", "zibou")
        page.click("#camera-teach")
        expect(page.locator("#camera-result")).to_contain_text("Silhouette enseignée")
        page.click("#camera-recall")
        expect(page.locator("#camera-result")).to_contain_text("Ressemblance")
        say_by_text("Bonjour", "Salut")
        assert "preview_frame" not in written_posts[-1]
        say_by_text("Que vois-tu ?", "zibou")
        expect(page.locator("#vision-status")).to_contain_text("192 × 192 px · 1 zone")
        say_by_text("Regarde !", "zibou")
        page.evaluate("Object.defineProperty(navigator,'connection',{configurable:true,value:{saveData:true}})")
        say_by_text("C’est quoi ça ?", "zibou")
        expect(page.locator("#vision-status")).to_contain_text("128 × 128 px · 1 zone")
        page.evaluate("delete navigator.connection")
        assert page.evaluate("visionLimit(33000)") == 128
        say_by_text("C’est quoi ça ?", "zibou")
        expect(page.locator("#vision-status")).to_contain_text("192 × 192 px · 1 zone")
        assert written_posts[-1].get("preview_frame")
        assert written_posts[-1].get("preview_frame") and written_posts[-1]["visual"]
        say_by_text("Ça, ce sont des zibou.", "s’appelle zibou")
        assert written_posts[-1].get("preview_frame") and written_posts[-1]["visual"]
        say_by_text("Cet objet sert à tracer.", "tracer")
        assert written_posts[-1].get("preview_frame") and written_posts[-1]["visual"]
        page.evaluate('window.recipeTriangle = true')
        page.wait_for_function("""() => {
            const c = document.createElement('canvas'); c.width=c.height=240;
            const g=c.getContext('2d'); g.drawImage(document.querySelector('video'),0,0);
            return g.getImageData(120,55,1,1).data[0] < 100;
        }""")
        page.click("#start-stream")
        status = page.locator("#stream-status")
        expect(status).to_contain_text("Je t’écoute")
        expect(page.locator("#stop-stream")).to_be_visible()
        assert page.locator("#share-photo").count() == 0
        # The eye stream must actually send without a photo button or microphone input.
        for _ in range(25):
            if frames.count("eyes") >= 2:
                break
            page.wait_for_timeout(100)
        assert frames.count("eyes") >= 2
        page.evaluate("pulse()")
        expect(history).to_contain_text("J’ai retenu que ça s’appelle farôli")
        page.click("#skip-reply")
        expect(status).to_contain_text("Je t’écoute")
        say_by_text("Que t’ai-je appris à propos du farôli ?", "lanterne ambrée")
        page.click("#camera-recall")
        expect(page.locator("#camera-result")).to_contain_text("farôli")
        page.click("#camera-stop")
        expect(page.locator("#camera-start")).to_be_visible()
        expect(page.locator("#stop-stream")).to_be_visible()
        sent_while_on = frames.count("eyes")
        for count in range(2, 7):
            expect(status).to_contain_text("Je t’écoute")
            page.evaluate("pulse()")
            for _ in range(80):
                if len(completions) >= count:
                    break
                page.wait_for_timeout(100)
            assert len(completions) == count, status.text_content()
            assert completions[-1]["saved"] and completions[-1]["spoken"], completions[-1]
        assert frames.count("eyes") == sent_while_on and "eyes-off" in frames
        assert "lecture programmée" in page.text_content("#timings")
        expect(status).to_contain_text("Je t’écoute")
        page.check("#retry-voice")
        page.evaluate("simulatedDrop()")
        expect(status).to_contain_text("Reconnexion")
        expect(status).to_contain_text("Je t’écoute")
        expect(page.locator("#retry-voice")).not_to_be_checked()
        assert page.evaluate("voiceSockets.length") == 2
        assert len(completions)==6
        page.evaluate("pulse()")
        expect(page.locator("#review-phrase")).to_be_visible()
        assert len(completions)==7 and not completions[-1]["saved"]
        page.fill("#message","Brouillon initial")
        page.click("#review-phrase")
        expect(page.locator("#message")).to_have_value("Brouillon initial")
        page.fill("#message","")
        page.click("#review-phrase")
        expect(page.locator("#message")).to_have_value("Je m’appelle")
        expect(page.locator("#review-phrase")).not_to_be_visible()
        page.fill("#message","")
        expect(page.locator("#start-stream")).to_be_visible()
        # Suppress the final acknowledgement in the browser after the commit.
        # The recovery endpoint must retrieve the written reply without replaying speech.
        page.click("#start-stream")
        expect(status).to_contain_text("Je t’écoute")
        page.evaluate("""() => {
            const ws=voiceSockets.at(-1), receive=ws.onmessage;
            ws.onmessage=e=>{
                if (typeof e.data==='string' && JSON.parse(e.data).type==='complete') {
                    simulatedDrop();
                } else receive(e);
            };
            pulse();
        }""")
        expect(status).to_contain_text("Réponse récupérée par écrit")
        expect(page.locator("#result")).to_contain_text("trésor")
        assert len(completions)==8 and completions[-1]["saved"]
        sent_before_local = frames.count("eyes")
        page.click("#camera-start")
        expect(page.locator("#camera-preview")).to_be_visible()
        expect(page.locator("#start-stream")).to_be_visible()
        assert frames.count("eyes") == sent_before_local
        page.evaluate("window.recipeAngle = 0.05")
        page.wait_for_timeout(350)
        page.fill("#visual-word", "meldori")
        page.click("#camera-teach-views")
        expect(page.locator("#camera-result")).to_contain_text("vue 2/3")
        page.evaluate("window.recipeAngle = 0.6")
        expect(page.locator("#camera-result")).to_contain_text("vue 3/3")
        page.evaluate("window.recipeAngle = 1.6")
        expect(page.locator("#camera-result")).to_contain_text("3 vues mémorisées")
        page.click("#camera-recall")
        expect(page.locator("#camera-result")).to_contain_text("meldori")
        page.click("#camera-stop")
        assert page.evaluate("""() => {
            const rate = 16000, data = new Float32Array(13600);
            for (let i = 0; i < data.length; i++) data[i] = Math.sin(2*Math.PI*731*i/rate);
            data.fill(0, 11000, 11500);
            const view = steadyWindow(data,rate);
            return view.length === 8000 && view.buffer === data.buffer &&
                view.byteOffset / 4 + view.length <= 11000 &&
                steadyWindow(new Float32Array(13600),rate).every(v=>v===0);
        }""")
        page.click("#tones summary")
        page.fill("#tone-name", "tavrin")
        page.click("#tone-teach")
        expect(page.locator("#tone-status")).to_contain_text("accord")
        for action, expected in (("teach","Son appris"), ("compare","Ressemblance possible")):
            page.check("#tone-consent")
            page.click("#tone-" + action)
            expect(page.locator("#tone-status")).to_contain_text("Écoute en cours")
            page.evaluate("pulse(1300)")
            expect(page.locator("#tone-status")).to_contain_text(expected)
            expect(page.locator("#tone-consent")).not_to_be_checked()
        page.check("#tone-consent")
        page.click("#tone-compare")
        page.click("#tone-stop")
        expect(page.locator("#tone-status")).to_contain_text("interrompue")
        say_by_text("Quels sons connais-tu ?", "tavrin")
        page.click("#identity summary")
        page.click("#enroll")
        expect(page.locator("#identity-status")).to_contain_text("accords")
        page.select_option("#modality", "voice")
        page.fill("#alias", "Profil-Fictif")
        for action, result in [("enroll", "enregistré"), ("verify", "Ressemblance")]:
            page.check("#supervisor")
            page.check("#participant")
            page.click("#" + action)
            expect(page.locator("#identity-status")).to_contain_text("maintenant")
            page.evaluate("pulse(1800)")
            expect(page.locator("#identity-status")).to_contain_text(result)
        expect(page.locator("#identity-status")).to_contain_text("Profil-Fictif")
        page.select_option("#profile-slot", "2")
        expect(page.locator("#alias")).to_have_value("")
        expect(page.locator("#participant")).not_to_be_checked()
        page.select_option("#profile-slot", "1")
        expect(page.locator("#alias")).to_have_value("Profil-Fictif")
        page.click("#revoke")
        expect(page.locator("#identity-status")).to_contain_text("révoqué")
        expect(page.locator("#alias")).to_have_value("")
        page.click("#saved-profiles summary")
        page.fill("#alias","Nivola")
        for action,result in [("save","non confirmé"),("save","chiffré"),("check","Nivola")]:
            # The persistent speaker vault must refuse the pure tone used in
            # the transient experiment. Then exercise the multi-band sample.
            page.fill("#profile-pass","essai fictif local 483")
            for box in ("supervisor","participant","retention"):
                page.check("#"+box)
            page.click("#"+action+"-profile")
            expect(page.locator("#identity-status")).to_contain_text("maintenant")
            page.evaluate("pulse(1800)" if result=="non confirmé" else "vowel()")
            expect(page.locator("#identity-status")).to_contain_text(result)
            expect(page.locator("#profile-pass")).to_have_value("")
            expect(page.locator("#retention")).not_to_be_checked()
        page.once("dialog",lambda dialog:dialog.accept())
        page.click("#delete-profile")
        expect(page.locator("#identity-status")).to_contain_text("révoqué")
        # Exercise the actual camera, Haar detection, cancellation and three-view POST.
        from base64 import b64decode, b64encode
        from tests.test_accelerated_volunteers import draw

        # React to the actual prompt in the page, independently of Playwright
        # polling delays. Neither the camera nor the capture path is mocked out.
        poses = [b64encode(draw(offset)).decode() for offset in (0, 2, -2)]
        uploads = []
        page.on("request", lambda r: uploads.append(r.post_data_json)
                if "/volunteers/face/" in r.url and r.url.endswith("/enroll") else None)
        page.evaluate("""poses => {
            window.volunteer = poses[0];
            window.prompts = [];
            const status = document.getElementById("identity-status");
            window.turnHead = new MutationObserver(() => {
                if (!window.moves) return;
                const text = status.textContent;
                const next = text.startsWith("Première vue") ? 1 :
                             text.startsWith("Deuxième vue") ? 2 : 0;
                if (next) {
                    window.prompts.push(next);
                    window.volunteer = poses[next];
                }
            });
            turnHead.observe(status, {childList:true});
        }""", poses)

        page.select_option("#modality","face")
        page.click('[data-open="vision"]')
        page.click("#camera-start")
        expect(page.locator("video")).to_have_js_property("videoWidth", 240)
        page.wait_for_function("""() => {
            const c = document.createElement('canvas'); c.width=c.height=240;
            const g = c.getContext('2d'); g.drawImage(document.querySelector('video'),0,0);
            const bytes = g.getImageData(0,0,240,240).data;
            const expected = atob(window.volunteer);
            return Array.from(expected).every((v,i)=>Math.abs(bytes[i*4]-v.charCodeAt(0))<=3);
        }""")
        page.fill("#alias","Zilane")
        for trial in ("cancel", "still", "moving"):
            page.evaluate("moves => {window.moves = moves}", trial == "moving")
            page.fill("#profile-pass","essai fictif local 483")
            for box in ("supervisor","participant","retention","three-face"):
                page.check("#"+box)
            page.click("#save-profile")
            expect(page.locator("#identity-status")).to_contain_text("Première vue")
            if trial == "cancel":
                page.uncheck("#participant")
                expect(page.locator("#identity-status")).to_contain_text("Capture annulée")
                expect(page.locator("#profile-pass")).to_have_value("")
                expect(page.locator("#three-face")).not_to_be_checked()
                continue
            if trial == "still":
                expect(page.locator("#identity-status")).to_contain_text("Deux vues identiques")
                expect(page.locator("#profile-pass")).to_have_value("")
                expect(page.locator("#participant")).not_to_be_checked()
                assert not uploads
                continue
            expect(page.locator("#identity-status")).to_contain_text("Trois vues chiffrées", timeout=8000)
        assert page.evaluate("turnHead.disconnect(); window.prompts") == [1, 2]
        assert len(uploads) == 1
        for expected, received in zip(poses, [uploads[0]["sample"], *uploads[0]["extra"]], strict=True):
            assert all(abs(a - b) <= 3 for a, b in zip(b64decode(expected), b64decode(received), strict=True))
        uploads.clear()
        # A joint comparison is explicit, never a search across slots.
        page.click("#pair-profile")
        expect(page.locator("#identity-status")).to_contain_text("accord conjoint")
        page.select_option("#modality","voice")
        page.fill("#alias","Zilane")
        for action in ("save", "pair"):
            page.fill("#profile-pass","essai fictif local 483")
            for box in ("supervisor","participant","retention"):
                page.check("#"+box)
            if action == "pair":
                page.check("#joint-consent")
            page.click("#"+action+"-profile")
            expect(page.locator("#identity-status")).to_contain_text("maintenant")
            page.evaluate("vowel()")
            expect(page.locator("#identity-status")).to_contain_text(
                "Profil chiffré" if action=="save" else "Zilane", timeout=8000)
            expect(page.locator("#joint-consent")).not_to_be_checked()
        page.once("dialog",lambda dialog:dialog.accept())
        page.click("#delete-profile")
        expect(page.locator("#identity-status")).to_contain_text("révoqué")
        page.select_option("#modality","face")
        page.once("dialog",lambda dialog:dialog.accept())
        page.click("#delete-profile")
        expect(page.locator("#identity-status")).to_contain_text("révoqué")
        page.click("#camera-stop")
        page.click('[data-open="memory"]')
        page.once("dialog",lambda dialog:dialog.accept())
        page.get_by_role("button", name="Oublier ce son · tavrin").click()
        expect(page.locator("#knowledge")).to_contain_text("Référence retirée")
        page.get_by_text("Gérer les vues apprises",exact=False).first.click()
        buttons = page.get_by_role("button", name="Retirer cette vue · meldori")
        expect(buttons).to_have_count(3)
        page.once("dialog",lambda dialog:dialog.accept())
        buttons.first.click()
        expect(page.locator("#knowledge details")).not_to_have_attribute("open","")
        page.locator("#knowledge details summary").click()
        expect(buttons).to_have_count(2)
        page.click("#private-backup summary")
        for name in ("key","again"):
            page.fill("#backup-"+name,"test archive synthétique 99")
        with page.expect_download(timeout=6000) as export:
            page.click("#backup-download")
        blob=export.value.path().read_bytes()
        assert blob.startswith(b"CEUI-MEMORY-1") and b"meldori" not in blob
        expect(page.locator("#backup-key")).to_have_value("")
        assert page.evaluate("tracks.every(t=>t.readyState==='ended')")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not errors, errors
    page.click("#logout")
    expect(page.locator("#login")).to_be_visible()
    page.close()


SPEECH = """
window.listenCount = 0;
window.said = [];
window.voiceAllowed = true;
class LocalRecognition {
    static async available(opts) {return opts.processLocally ? 'available' : 'unavailable';}
    get processLocally() {return this.local;}
    set processLocally(v) {this.local=v;}
    start() {
        if (!this.local || this.lang!=='fr-FR') throw Error('unexpected dictation');
        window.listenCount++;
        window.rec=this;
        this.onstart();
    }
    abort() {window.aborted=true;}
}
window.SpeechRecognition=LocalRecognition;
window.say = phrase => {
    const row = [{transcript:phrase}]; row.isFinal=true;
    window.rec.onresult({resultIndex:0,results:[row]});
    window.rec.onend();
};
window.SpeechSynthesisUtterance=class {constructor(text) {this.text=text;}};
Object.defineProperty(window,'speechSynthesis',{value:Object.assign(new EventTarget(), {
    getVoices:()=>[{lang:'fr-FR',localService:window.voiceAllowed}],
    speak:utterance=>{
        if (!utterance.voice.localService) throw Error('remote speech');
        window.said.push(utterance.text);
        window.reading=utterance;
    },
    cancel:()=>{window.stopped=true;}
})});
"""


def check_local_speech(browser, url, token):
    page = browser.new_page(
        viewport={"width": 360, "height": 760}, is_mobile=True, has_touch=True
    )
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("websocket", lambda ws: errors.append("Unexpected WebSocket"))
    page.on(
        "request",
        lambda req: (
            errors.append("Unexpected remote request")
            if not req.url.startswith(url)
            else None
        ),
    )
    page.add_init_script(SPEECH)
    page.goto(url)
    page.fill("#token", token)
    page.click("#login button")
    page.get_by_text("Outils d’apprentissage", exact=True).click()
    page.click('[data-open="voice"]')
    page.click("#local-start")
    assert page.evaluate("listenCount") == 0
    page.evaluate("window.voiceAllowed=false")
    page.check("#local-consent")
    page.click("#local-start")
    expect(page.locator("#local-status")).to_contain_text("Aucune voix française locale")
    assert page.evaluate("listenCount") == 0
    page.evaluate("window.voiceAllowed=true; speechSynthesis.dispatchEvent(new Event('voiceschanged'))")
    expect(page.locator("#local-status")).to_contain_text("Le micro est coupé")
    expect(page.locator("#local-status")).to_contain_text("Appuie à nouveau")
    assert page.evaluate("listenCount") == 0
    page.fill("#message", "mon brouillon")
    page.click("#local-start")
    status = page.locator("#local-status")
    expect(status).to_contain_text("Je t’écoute")
    page.evaluate("say('Que signifie zibou ?')")
    expect(status).to_contain_text("Chappie te répond")
    assert "un trésor" in page.evaluate("said[0]")
    assert page.evaluate("listenCount") == 1
    page.evaluate("reading.onend()")
    expect(status).to_contain_text("Je t’écoute")
    page.evaluate("say('Un talou, c’est une petite étoile.')")
    expect(page.locator("#word")).to_have_value("talou")
    expect(page.locator("#meaning")).to_have_value("une petite étoile")
    expect(page.locator("#confirmed")).not_to_be_checked()
    expect(page.locator("#local-stop")).to_be_disabled()
    page.check("#confirmed")
    page.click("#teach")
    expect(page.locator("#conversation")).to_contain_text("J’ai retenu que « talou »")
    expect(page.locator("#message")).to_have_value("mon brouillon")
    page.check("#local-consent")
    page.click("#local-start")
    expect(status).to_contain_text("Je t’écoute")
    page.uncheck("#local-consent")
    assert page.evaluate("aborted")
    page.evaluate("say('phrase après arrêt')")
    page.click("#sync")
    expect(page.locator("#result")).to_contain_text("actualisés")
    expect(page.locator("#conversation")).not_to_contain_text("phrase après arrêt")
    page.click("#listen-reply")
    assert "talou" in page.evaluate("said.at(-1)")
    page.click("#listen-reply")
    assert page.evaluate("stopped")
    assert not errors, errors
    page.close()
    print(
        "OK · local speech simulation, dictation consent, turn taking, draft, one lesson, cancellation"
    )


def run(root):
    calls, memories, events = [], [], []

    class Session:
        async def send_realtime_input(self, **frame):
            events.extend(frame)

        async def send_tool_response(self, *, function_responses):
            self.script = function_responses.response["texte"]

        async def receive(self):
            calls.append(1)
            if len(calls)==7:
                yield SimpleNamespace(data=None,tool_call=None,server_content=SimpleNamespace(
                    interrupted=False,turn_complete=True,output_transcription=None,
                    input_transcription=SimpleNamespace(text="Je m’appelle",finished=False)))
                return
            call = SimpleNamespace(id="call", name="reponse_de_chappie", args={"vision": len(calls) == 1})
            yield SimpleNamespace(
                data=None, tool_call=SimpleNamespace(function_calls=[call]),
                server_content=SimpleNamespace(
                    interrupted=False, turn_complete=False,
                    input_transcription=SimpleNamespace(text=VOICE_LESSON if len(calls) == 1 else "zibou ?"),
                    output_transcription=None,
                ),
            )
            yield SimpleNamespace(
                data=b"\x00\x05\x00\xfb"*(24000 if len(calls)==1 else 1200), tool_call=None,
                server_content=SimpleNamespace(
                    interrupted=False, turn_complete=True,
                    input_transcription=None, output_transcription=SimpleNamespace(text=self.script),
                ),
            )

    @asynccontextmanager
    async def connect(ctx):
        memories.append(ctx)
        yield Session()

    connect.brain_directed = True
    initialize_workspace(root)
    env = build_environment(root, {})
    env["CHAPPIE_PROFILE"] = "ultra_intelligent_recipe"
    # Exercise version-specific counters even in an unarchived test checkout.
    version = Path(__file__).with_name("accelerated_revision.txt").read_text().strip()
    if version.startswith("$Format"):
        version = "a" * 40  # isolated synthetic journal only
    app = create_recipe_app(env, None, stream=connect, live_turn_limit=None, identity=True, version=version)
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
            check_local_speech(browser, url, env["CHAPPIE_API_TOKEN"])
            browser.close()
        finally:
            server.should_exit = True
            thread.join(5)
    assert len(memories) >= 2 and len(calls) == 8 and events.count("video") >= 1
    assert VOICE_LESSON in memories[1]["taught_facts"]
    assert sorted(memories[0]["personal_definitions"], key=lambda item: item["word"]) == [
        {"word": "mélune", "meaning": "une poche cousue"},
        {"word": "zibou", "meaning": "un trésor"}
    ]
    assert memories[0]["personal_visual_labels"] == ["zibou"]
    print(
        "OK · desktop + mobile viewport, shared history, correction, camera, six simulated Live turns + one interrupted transcription + one recovered receipt, independent camera and voice switches"
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        run(Path(root) / "recipe")
