"""Regression cases from the Dec. 26 session. All media and lessons are synthetic."""

import asyncio
import base64
from pathlib import Path
import sys
from types import SimpleNamespace as Event
from uuid import uuid4

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from accelerated_brain import converse, decide_live, knowledge, history
from accelerated_stream import brain_directed_answer
from accelerated_recipe_workspace import initialize_workspace
from learning.visual_perception import perceive, separated_views, UnusableSilhouette
from .test_accelerated_archive import client_at, EXPORT, restore_fresh
from .test_accelerated_shared_perception import shoe


@pytest.fixture
def ws(tmp_path):
    path = tmp_path / "fresh"
    initialize_workspace(path)
    return path


def say(ws, text):
    return converse(ws, str(uuid4()), text, immediate=True)


@pytest.mark.parametrize("person,nickname", [("Julien", "Chapi"), ("Maël", "Kolvia")])
def test_introduce_then_switch_channel(ws, person, nickname):
    response = say(ws, f"Je m'appelle {person} et toi ?")
    assert (
        response["personal_learning"]
        and person in response["reply"]
        and "Chappie" in response["reply"]
    )
    assert not say(ws, "Tu es Chappie")["personal_learning"]
    assert say(ws, "Tu t’appelles " + nickname)["personal_learning"]
    assert person in say(ws, "Comment je m’appelle ?")["reply"]
    assert (
        nickname in decide_live(ws, "question", "Et toi ?", False, None, False)["reply"]
    )
    assert nickname in say(ws, "Comment tu t’appelles ?")["reply"]
    assert not say(ws, "Tu es Chappie")["personal_learning"]
    assert nickname in say(ws, "Quel est ton surnom ?")["reply"]
    say(ws, "Les étuis : lom, nère, bir.")
    assert nickname not in say(ws, "Et toi ?")["reply"]
    assert not say(ws, "Il s’appelle Korén et toi ?")["personal_learning"]
    assert person in say(ws, "Quel est mon nom ?")["reply"]


def test_mixed_intent_still_respects_consent(ws):
    first = converse(ws, "offer", "Je m’appelle Vélia, et toi ?")
    assert not first["personal_learning"] and "confirme" in first["reply"]
    assert converse(ws, "confirmed", "Oui")["personal_learning"]
    assert not say(ws, "Je m’appelle Naril et toi ?")["personal_learning"]
    say(ws, "non")
    assert "Vélia" in say(ws, "Qui suis-je ?")["reply"]


@pytest.mark.parametrize(
    "topic,unit,names",
    [
        (
            "jours de la semaine",
            "jour de la semaine",
            "lundi mardi mercredi jeudi vendredi samedi dimanche",
        ),
        ("niveaux de tri", "niveaux de tri", "nilo mora rala sova"),
        ("balises du port", "balise du port", "tali birne solva frilo"),
    ],
)
def test_offer_binding_order_ellipsis_and_archive(ws, tmp_path, topic, unit, names):
    words = names.split()
    assert words[0] not in say(ws, "Est-ce que tu connais les " + topic + " ?")["reply"]
    assert not say(ws, names.capitalize())["personal_learning"]
    assert not knowledge(ws, "")["sequences"]
    assert say(ws, "C'est les " + topic + " que je t'ai donnés")["personal_learning"]
    assert "position 1" in say(ws, words[0] + " le premier " + unit)["reply"]
    assert (
        words[2]
        in decide_live(
            ws, "oral", "Quel est le troisième " + unit + " ?", False, None, False
        )["reply"]
    )
    assert words[3] in say(ws, "Et après ?")["reply"]
    assert words[2] in say(ws, "Et avant ?")["reply"]
    assert words[1] in say(ws, "Qui vient après " + words[0] + " ?")["reply"]
    with client_at(ws) as client:
        blob = client.post(
            EXPORT,
            headers={"x-recipe-export": "encrypted"},
            content="secret de test synthétique",
        )
        assert blob.status_code == 200
    path = tmp_path / "archive.ceui"
    path.write_bytes(blob.content)
    target = tmp_path / "copy"
    restore_fresh(path, "secret de test synthétique", target)
    assert words[-1] in say(target, "Récite les " + topic)["reply"]
    assert knowledge(ws, "")["sequences"] == knowledge(target, "")["sequences"]


def test_lists_refuse_uncertainty_and_conflicting_replay(ws):
    for text in [
        "Les couleurs : bleu, rouge ?",
        "Les couleurs : noir ou violet, beige",
        "Les couleurs : cyan, bleu,",
        "Les couleurs : bleu, bleu",
        "Et après ?",
    ]:
        assert not say(ws, text)["personal_learning"]
    original = "Les repères : azur, rouge et vert."
    assert decide_live(
        ws, "preview", original, False, None, False, immediate=True, live_preview=True
    )
    assert not knowledge(ws, "")["sequences"]
    assert decide_live(ws, "final", original, False, None, False, immediate=True)[
        "personal_learning"
    ]
    assert not say(ws, original)["personal_learning"]
    assert not say(ws, "Les repères : jaune, noir.")["personal_learning"]
    assert "rouge" in say(ws, "Quel est le deuxième repère ?")["reply"]
    assert say(ws, "Corrige les repères : jaune, noir.")["personal_learning"]
    assert "noir" in say(ws, "Qui vient après jaune ?")["reply"]
    assert "rouge" not in say(ws, "Récite les repères")["reply"]
    assert "pas" in say(ws, "Bleu fait partie des repères ?")["reply"]
    say(ws, "Bonjour")
    assert not say(ws, "C’est les signaux que je t’ai donnés")["personal_learning"]


def busy(colour):
    scene = (
        np.frombuffer(shoe(colour, size=192)[2:], np.uint8).reshape(192, 192, 4).copy()
    )
    y, x = np.indices((192, 192))
    background = scene[:, :, 0] == 245
    scene[background, :3] = np.where(
        ((x // 16 + y // 16) % 2)[background, None], 190, 90
    )
    return scene


def test_busy_background_acquisition_and_colour_grounding(ws):
    red = (208, 21, 28)
    blue = (10, 25, 206)
    with client_at(ws) as client:

        def camera(text, scene):
            raw = bytes([scene.shape[1], scene.shape[0]]) + scene.tobytes()
            result = client.post(
                "/recipe/chat",
                json={
                    "message": text,
                    "request_id": str(uuid4()),
                    "visual": True,
                    "preview_frame": base64.b64encode(raw).decode(),
                },
            )
            assert result.status_code == 200, result.text
            return result.json()

        first = camera("C’est quoi ça ?", busy(red))
        assert (
            not first["personal_learning"]
            and first["vision"]["recognition"] == "unknown"
        )
        assert not knowledge(ws, "")["objects"]
        assert camera("Ça s’appelle un briquet.", busy(red))["visual_learned"]
        assert camera("Ceci est un maviro.", busy(blue))["visual_learned"]

        def pair(a, b):
            return np.concatenate([busy(c)[::2, ::2] for c in (a, b)], axis=1)

        for a, b in [(red, blue), (blue, red)]:
            answer = camera("Comment ça s'appelle le truc rouge ?", pair(a, b))
            assert "briquet" in answer["reply"] and "maviro" not in answer["reply"]
            assert answer["vision"]["regions"] == 2
        for c in (blue, red):
            uncertain = camera("C’est quoi l’objet rouge ?", pair(c, c))
            assert (
                "briquet" not in uncertain["reply"]
                and not uncertain["personal_learning"]
            )
        assert (
            "maviro"
            not in camera("Comment ça s’appelle le truc rouge ?", busy(blue))["reply"]
        )


@pytest.mark.parametrize(
    "reason",
    ["missing_input", "incomplete_input", "unconfirmed_input", "provider_no_audio"],
)
def test_silent_provider_or_partial_transcript(ws, reason):
    class Session:
        async def send_tool_response(self, **kwargs):
            self.approved = kwargs["function_responses"].response["texte"]

        async def receive(self):
            text = "" if reason == "missing_input" else "Les routes : ora, rima, vado"
            final = {"unconfirmed_input": None, "incomplete_input": False}.get(
                reason, True
            )
            call = Event(
                function_calls=[
                    Event(id="v", name="reponse_de_chappie", args={"vision": False})
                ]
            )
            yield Event(
                data=None,
                tool_call=call if reason == "provider_no_audio" else None,
                server_content=Event(
                    interrupted=False,
                    turn_complete=True,
                    output_transcription=None,
                    input_transcription=Event(text=text, finished=final),
                ),
            )

    async def decide(text, vision, reformulation=None, preview=False):
        return decide_live(
            ws, "turn", text, vision, None, False, immediate=True, live_preview=preview
        )

    recovery = {}
    receipt, spoken = asyncio.run(
        brain_directed_answer(Event(), Session(), {}, decide, recovery)
    )
    assert not spoken
    if reason == "provider_no_audio":
        assert (
            receipt["audio_reason"] == reason
            and "vado" in receipt["reply"]
            and len(history(ws)) == 2
        )
    else:
        assert receipt is None and recovery["reason"] == reason
        assert ("draft" in recovery) == (reason != "missing_input")
        assert not history(ws) and not knowledge(ws, "")["sequences"]


def test_explicit_category_edges_and_followups(ws):
    assert say(ws, "Les sylves : davir, ornée, buval.")["personal_learning"]
    assert "davir" in say(ws, "Quelle est la première sylve ?")["reply"]
    assert "buval" in say(ws, "Et la dernière ?")["reply"]
    assert "buval" in say(ws, "Laquelle ?")["reply"]
    assert "déduis" not in say(ws, "Davir fait partie des trellises ?")["reply"]
    assert say(ws, "Les sous-catégories des trellises : sylves, coudes.")[
        "personal_learning"
    ]
    assert "sylves → davir" in say(ws, "Davir fait partie des trellises ?")["reply"]
    assert not say(ws, "Non, les sylves : virane, bival.")["personal_learning"]
    assert say(ws, "Correction : les sylves : virane, bival.")["personal_learning"]
    assert "déduis" not in say(ws, "Davir fait partie des trellises ?")["reply"]


def article(packet=False, angle=0, size=192):
    """Two distinct synthetic articles on a recurring patterned background."""
    import cv2

    y, x = np.indices((192, 192))
    frame = np.full((192, 192, 4), 255, np.uint8)
    frame[:, :, :3] = np.where(((x // 16 + y // 16) % 2)[:, :, None], 190, 90)
    layer = np.zeros_like(frame)
    if packet:
        layer[38:155, 54:139] = (25, 45, 180, 255)
        layer[55:60, 54:139] = (247, 228, 151, 255)
        layer[110:139, 62:131] = (235, 235, 245, 255)
    else:
        layer[57:158, 76:115] = (202, 30, 18, 255)
        layer[39:57, 76:102] = (45, 55, 72, 255)
        layer[51:57, 102:115] = (235, 111, 12, 255)
        layer[35:42, 91:101] = (28, 40, 52, 255)
    layer = cv2.warpAffine(
        layer,
        cv2.getRotationMatrix2D((96, 96), angle, 1),
        (192, 192),
        flags=cv2.INTER_NEAREST,
    )
    visible = layer[:, :, 3] > 0
    frame[visible] = layer[visible]
    return (
        bytes([size, size])
        + cv2.resize(frame, (size, size), interpolation=cv2.INTER_NEAREST).tobytes()
    )


def test_recent_teaching_is_not_a_new_detection(ws):
    def see(text, frame):
        return decide_live(ws, str(uuid4()), text, True, frame, True, immediate=True)

    assert see("Ça s’appelle un briquet.", article(size=128))["visual_learned"]
    assert "briquet" in say(ws, "Celui que je viens de te montrer.")["reply"]
    assert "briquet" not in say(ws, "Celui que je viens de te montrer.")["reply"]
    assert "briquet" in see("C'est quoi ça ?", article(angle=12))["reply"]
    assert "briquet" not in see("C’est quoi ça ?", article(True))["reply"]
    assert see("Ça s'appelle un paquet de cigarettes.", article(True))["visual_learned"]
    assert "paquet" in see("C’est quoi ça ?", article(True, angle=-9))["reply"]
    assert "tiens" in see("L'objet dans ma main.", article(True))["reply"]
    pair = np.concatenate(
        [
            np.frombuffer(article(p, size=96)[2:], np.uint8).reshape(96, 96, 4)
            for p in (False, True)
        ],
        axis=1,
    )
    frame = bytes([192, 96]) + pair.tobytes()
    assert "briquet" in see("Celui de gauche.", frame)["reply"]
    assert "paquet" in see("Celle à droite.", frame)["reply"]
    assert see("Celui que je tiens", frame)["vision"]["recognition"] == "ambiguous"


def test_reversed_colour_marking_is_not_alignment_evidence(ws):
    original = article()
    assert decide_live(
        ws, "first", "Ceci est un nérivo.", True, original, True, immediate=True
    )["visual_learned"]
    for angle in (0, 12, 30):
        data = article(angle=angle)
        rgba = np.frombuffer(data[2:], np.uint8).reshape(192, 192, 4).copy()
        cap = rgba[:, :, 0] == 45
        body = rgba[:, :, 0] == 202
        rgba[cap, :3] = (202, 30, 18)
        rgba[body & (np.indices(body.shape)[0] < 101), :3] = (45, 55, 72)
        reply = decide_live(
            ws, str(uuid4()), "C'est quoi ça ?", True, data[:2] + rgba.tobytes(), True
        )
        assert (
            not reply["personal_learning"]
            and reply["vision"]["recognition"] == "unknown"
        )


def test_one_turn_teach_and_use_typed_position(ws):
    message = "Les balises : soie, océan, buis, prune. Quelle est la deuxième balise ?"
    assert not say(ws, "Les arbres sont très grands.")["personal_learning"]
    assert not say(ws, "Les pistes : onze, douze. Quelle est la première voie ?")[
        "personal_learning"
    ]
    result = converse(ws, "multi", message, immediate=True)
    assert (
        result["personal_learning"]
        and "position 2" in result["reply"]
        and "océan" in result["reply"]
    )
    assert converse(ws, "multi", message, immediate=True)["reply"] == result["reply"]
    assert (
        "buis" in decide_live(ws, "follow", "Et ensuite ?", False, None, False)["reply"]
    )
    assert "buis" in say(ws, "Pourquoi ?")["reply"]
    assert "prune" in say(ws, "Et après ?")["reply"]
    say(ws, "Bonjour !")
    assert "prune" not in say(ws, "Le précédent ?")["reply"]
    assert "prune" in say(ws, "Peux-tu me rappeler les balises ?")["reply"]


def test_aborted_voice_cursor_cannot_redirect_history(ws):
    say(ws, "Les nacres : brune, sombre, pâle.")
    say(ws, "Quelle est la première nacre ?")
    decide_live(
        ws,
        "temp",
        "Quelle est la dernière nacre ?",
        False,
        None,
        False,
        live_preview=True,
    )
    assert "sombre" in say(ws, "Et après ?")["reply"]
    from accelerated_brain import database

    with database(ws) as db:
        db.execute("UPDATE conversations SET created_at=datetime('now','-1 hour')")
    assert "pâle" not in say(ws, "Et après ?")["reply"]


@pytest.mark.parametrize(
    "final", ["Je m'appelle Solina", "Je m'appelle Solina mais", "Je m'appelle "]
)
def test_cumulative_voice_fragment_has_only_one_owner(ws, final):
    heard = []

    class Provider:
        async def send_tool_response(self, **kw):
            pass

        async def receive(self):
            for text, done in [("Je m'appelle ", False), (final, True)]:
                call = Event(
                    function_calls=[
                        Event(
                            id="say", name="reponse_de_chappie", args={"vision": False}
                        )
                    ]
                )
                yield Event(
                    data=None,
                    tool_call=call if done else None,
                    server_content=Event(
                        interrupted=False,
                        turn_complete=done,
                        output_transcription=None,
                        input_transcription=Event(text=text, finished=done),
                    ),
                )

    async def decide(text, vision, reformulation=None, preview=False):
        if not preview:
            heard.append(text)
        return decide_live(
            ws, "turn", text, vision, None, False, immediate=True, live_preview=preview
        )

    recovery = {}
    receipt, spoken = asyncio.run(
        brain_directed_answer(Event(), Provider(), {}, decide, recovery)
    )
    assert not spoken
    if final.endswith("Solina"):
        assert (
            heard == [final] and receipt["personal_learning"] and len(history(ws)) == 2
        )
        assert "Solina" in say(ws, "Quel est mon prénom ?")["reply"]
    else:
        assert receipt is None and not heard and not history(ws)
        assert recovery["reason"] == "incomplete_input"


def test_spoken_duplicate_perspectives_report_only_one_view(ws):
    frame = article()
    descriptor = perceive(frame[2:], *frame[:2])
    result = decide_live(ws, "duplicate-perspectives", "Ceci est un norivo.", True,
                         frame, True, immediate=True,
                         perspectives=lambda: [descriptor, descriptor])
    assert result["visual_learned"]
    assert result["vision"]["views_learned"] == 1
    assert "une vue distincte" in result["reply"]
    assert "norivo" in decide_live(ws, "recall-norivo", "C'est quoi ça ?", True,
                                  frame, True, immediate=True)["reply"]


def test_spoken_distinct_perspectives_survive_archive_restore(ws, tmp_path):
    frames = [article(angle=angle) for angle in (0, 90)]
    extra = perceive(frames[1][2:], *frames[1][:2])
    result = decide_live(ws, "distinct-perspectives", "Ceci est un talivo.", True,
                         frames[0], True, immediate=True, perspectives=lambda: [extra])
    assert result["visual_learned"]
    assert result["vision"]["views_learned"] == 2
    assert "2 vues distinctes" in result["reply"]
    with client_at(ws) as client:
        blob = client.post(EXPORT, headers={"x-recipe-export": "encrypted"},
                           content="secret de test synthétique")
        assert blob.status_code == 200
    path = tmp_path / "multiview.ceui"
    path.write_bytes(blob.content)
    target = tmp_path / "restored-views"
    restore_fresh(path, "secret de test synthétique", target)
    for i, frame in enumerate(frames):
        reply = decide_live(target, f"recall-view-{i}", "C'est quoi ça ?", True,
                            frame, True, immediate=True)
        assert "talivo" in reply["reply"]


def test_distinct_views_preserve_changed_hue_distribution():
    from accelerated_visual_recipe import distinct_views
    frame = article()
    mask, surface = perceive(frame[2:], *frame[:2])
    changed = list(surface)
    source = max(range(4, 11), key=lambda i: changed[i])
    target = min(range(4, 11), key=lambda i: changed[i])
    assert changed[source] >= 30 and changed[target] <= 225
    changed[source] -= 30
    changed[target] += 30
    assert len(distinct_views([(mask, surface), (mask, surface)])) == 1
    assert len(distinct_views([(mask, surface), (mask, changed)])) == 2
    assert len(distinct_views([(mask, changed), (mask, surface)])) == 2


def test_distinct_views_ignore_small_hue_histogram_jitter():
    from accelerated_visual_recipe import distinct_views
    frame = article()
    mask, surface = perceive(frame[2:], *frame[:2])
    changed = list(surface)
    source = max(range(4, 11), key=lambda i: changed[i])
    target = min(range(4, 11), key=lambda i: changed[i])
    changed[source] -= 10
    changed[target] += 10
    assert len(distinct_views([(mask, surface), (mask, changed)])) == 1
    assert len(distinct_views([(mask, changed), (mask, surface)])) == 1


def test_learned_article_under_moderate_uniform_light_change(ws):
    frame = article()
    assert decide_live(ws, "light-lesson", "Ceci est un lorivo.", True, frame, True,
                       immediate=True)["visual_learned"]
    for i, gain in enumerate((0.85, 1.12)):
        pixels = np.frombuffer(frame[2:], np.uint8).reshape(192, 192, 4).copy()
        pixels[:, :, :3] = np.clip(pixels[:, :, :3].astype(float) * gain, 0, 255).astype(np.uint8)
        changed = frame[:2] + pixels.tobytes()
        result = decide_live(ws, f"light-recall-{i}", "C'est quoi ça ?", True, changed, True, immediate=True)
        assert "lorivo" in result["reply"]
        assert not result["visual_learned"]
