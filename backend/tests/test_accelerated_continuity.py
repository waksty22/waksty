"""Fresh frames and bounded turn context, using synthetic images only."""
from uuid import uuid4
from base64 import b64encode

import pytest

from tests.test_accelerated_shared_perception import (
    converse, database, decide_live, initialize_workspace, shoe,
)
from tests.test_accelerated_archive import client_at


@pytest.mark.parametrize("written", [True, False])
def test_do_not_carry_a_label_to_another_frame(tmp_path, written):
    ws = tmp_path / "recipe"
    initialize_workspace(ws)
    frame = shoe((180, 39, 20))

    def submit(text, image):
        return decide_live(ws, str(uuid4()), text, False, image, True, written_visual=written)

    assert submit("Cela s’appelle une dorive.", frame)["visual_learned"]
    assert submit("Cet objet est rouge.", frame)["personal_learning"]
    assert submit("Cela sert à classer des échantillons.", frame)["personal_learning"]
    assert not submit("La texture de cet objet est lisse.", shoe((17, 40, 204)))["personal_learning"]
    assert submit("Cet objet s’appelle une dorive.", frame)["visual_learned"]
    assert not submit("Cet objet sert à classer des échantillons.", None)["personal_learning"]
    with database(ws) as db:
        assert {r[0] for r in db.execute("SELECT property_value FROM object_properties")} == {
            "rouge", "classer des échantillons"
        }
    assert "classer" in converse(ws, "ask", "La dorive sert à quoi ?")["reply"]
    assert "rouge" in converse(ws, "ask2", "La dorive est de quelle couleur ?")["reply"]


def test_previous_requires_two_explicit_lessons_and_no_topic_change(tmp_path):
    ws = tmp_path / "objects"
    initialize_workspace(ws)

    def teach(label, colour):
        assert decide_live(ws, str(uuid4()), f"Ceci est un {label}.", True, shoe(colour), True)["visual_learned"]

    first, second = (196, 39, 36), (20, 32, 180)
    teach("meriso", first)
    assert not converse(ws, "single", "Le précédent est jaune.")["personal_learning"]
    teach("meriso", first)
    teach("talino", second)
    assert converse(ws, "previous", "Le précédent sert à déplier la toile.")["personal_learning"]
    assert "déplier" in decide_live(ws,"ask","À quoi sert le meriso ?",False,None,False)["reply"]
    assert "déplier" not in converse(ws, "other", "À quoi sert le talino ?")["reply"]
    assert not converse(ws, "stale", "Cela est bleu.")["personal_learning"]
    assert not converse(ws, "cut", "Le talino sert à ranger les")["personal_learning"]
    assert not converse(ws, "uncertain", "Le meriso sert à trier.")["personal_learning"]
    assert converse(ws, "correct", "Le meriso sert à trier au lieu de déplier la toile.")["personal_learning"]
    assert "trier" in converse(ws, "again", "Quel est l’usage du meriso ?")["reply"]


def test_camera_replay_preserves_only_first_association(tmp_path):
    ws = tmp_path / "replay"
    initialize_workspace(ws)
    frame = b64encode(shoe((173, 68, 32))).decode("ascii")
    with client_at(ws) as client:
        def post(phrase, request):
            return client.post("/recipe/chat",json=dict(visual=True, preview_frame=frame,
                               request_id=request, message=phrase)).raise_for_status().json()
        assert post("Cet objet s’appelle nariso.", str(uuid4()))["visual_learned"]
        request = str(uuid4())
        assert post("Cet objet sert à mesurer.", request)["personal_learning"]
        assert post("Cet objet sert à mesurer.", request)["personal_learning"]
    with database(ws) as db:
        assert db.execute("SELECT COUNT(*) FROM recipe_turns").fetchone()[0] == 2
        assert db.execute("SELECT COUNT(*) FROM object_properties").fetchone()[0] == 1


def test_campaign_with_two_category_members_and_a_third_object(tmp_path):
    ws = tmp_path / "guide"
    initialize_workspace(ws)

    def send(text):
        return converse(ws, str(uuid4()), text, immediate=True)

    for name, colour in zip(("solane", "velune", "navire"),
                            ((190, 39, 20), (13, 30, 190), (30, 191, 44))):
        assert decide_live(ws, str(uuid4()), f"Cet objet s’appelle {name}.", True,
                           shoe(colour), True, written_visual=True)["visual_learned"]
    for fact in ("Le solane est rouge.", "Le velune est bleu.", "Le solane est un lorive.",
                 "Le velune est un lorive.", "Le solane est à gauche du velune.",
                 "Le velune est à gauche du navire."):
        assert send(fact)["personal_learning"], fact
    comparison = send("Compare le solane et le velune.")["reply"]
    assert all(value in comparison for value in ("rouge", "bleu", "lorive"))
    assert "déduis" in send("Est-ce que le solane est à gauche du navire ?")["reply"]
    assert "droite" in send("Où est le velune ?")["reply"]
    assert not send("Le solane est un zerile.")["personal_learning"]
    answer = send("Quels objets sont dans la catégorie lorive ?")["reply"]
    assert "solane" in answer and "velune" in answer and "navire" not in answer


def test_provider_cannot_swap_an_explicit_recall_target(tmp_path):
    ws = tmp_path / "offline"
    initialize_workspace(ws)
    for word, fact in [("monuvi", "un fil souple"), ("piravi", "un objet fragile")]:
        assert converse(ws, word, f"{word} désigne {fact}.", immediate=True)["personal_learning"]
    wrong = "Que signifie piravi ?"
    for index, phrase in enumerate(["Que signifie monuvi ?", "Que veut dire monuvi ?", "C’est quoi monuvi ?"]):
        answer = decide_live(ws, str(index), phrase, False, None, False, reformulation=wrong)
        assert not answer["personal_learning"]
        assert "souple" in answer["reply"] and "fragile" not in answer["reply"]
    unknown = decide_live(ws, "unknown", "Que signifie tovito ?", False, None, False, reformulation=wrong)
    assert "fragile" not in unknown["reply"] and "tovito" in unknown["reply"]


@pytest.mark.parametrize("output", ["faithful","invention","early","late","partial"])
def test_single_voice_turn_also_requires_the_brain(tmp_path, monkeypatch, output):
    from types import SimpleNamespace as Record
    from contextlib import asynccontextmanager
    import accelerated_stream
    from accelerated_recipe_api import create_recipe_app
    from accelerated_recipe_environment import build_environment
    from accelerated_live_turn import make_gemini_live_turn
    from fastapi.testclient import TestClient

    ws = tmp_path / "solo"
    initialize_workspace(ws)
    env = build_environment(ws, {})
    env["CHAPPIE_PROFILE"] = "ultra_intelligent_recipe"
    converse(ws, "lesson", "Orivane signifie une étoile argentée.", immediate=True)
    inputs, approved = [], []
    question = "Que signifie orivane ?"

    class Session:
        async def send_realtime_input(self, **kw):
            inputs.extend(kw)
        async def send_tool_response(self, *, function_responses):
            approved.append(function_responses.response["texte"])
        async def receive(self):
            call = Record(id="a", name="reponse_de_chappie", args={"vision":False})
            yield Record(server_content=Record(
                input_transcription=Record(text=question, finished=True), output_transcription=None,
                interrupted=False, turn_complete=False), tool_call=Record(function_calls=[call]),
                data=b"aa" if output=="early" else None)
            assert "argentée" in approved[0]
            yield Record(server_content=Record(
                input_transcription=Record(text=" la", finished=False) if output=="late" else None,
                output_transcription=Record(text="réponse différente" if output=="invention" else approved[0],
                                            finished=output!="partial"),
                interrupted=False, turn_complete=True), tool_call=None, data=b"\x00\x05\x00\xfb"*600)

    @asynccontextmanager
    async def connect(context):
        assert not context
        yield Session()

    monkeypatch.setattr(accelerated_stream,"connect_gemini",lambda *args: connect)
    app = create_recipe_app(env, None, live_turn=make_gemini_live_turn("offline", "synthetic"))
    headers = {"Authorization":"Bearer "+env["CHAPPIE_API_TOKEN"],
               "Content-Type":"application/octet-stream", "X-Recipe-Live":"confirmed"}
    with TestClient(app) as client:
        response = client.post("/recipe/live/turn", headers=headers, content=bytes(18000))
        assert response.status_code == (200 if output=="faithful" else 502)
        assert response.content.startswith(b"RIFF") == (output=="faithful")
        assert inputs == ["activity_start", "audio", "audio", "activity_end"]
    with database(ws) as db:
        assert db.execute("SELECT COUNT(*) FROM recipe_turns").fetchone()[0] == 1


def test_explicit_audio_intent_does_not_authorize_truncated_lessons(tmp_path):
    ws = tmp_path / "clipped"
    initialize_workspace(ws)
    for utterance in ("Retiens que mon projet est la…", "Je suis ton ami...",
                      "Le dovan sert à", "Talire signifie une"):
        answer = decide_live(ws, str(uuid4()), utterance, False, None, False, teaching=True)
        assert not answer["personal_learning"] and not answer["saved"]
    with database(ws) as db:
        assert not db.execute("SELECT 1 FROM recipe_turns").fetchone()


def test_correct_position_keeps_other_axes_and_rejects_guesses(tmp_path):
    ws = tmp_path / "moving"
    initialize_workspace(ws)
    for word, view in (("tavor", shoe((183,44,31))), ("finel", shoe((11,60,194)))):
        assert decide_live(ws, word, "Ceci est un " + word, True, view, True)["visual_learned"]

    def chat(message):
        return converse(ws, str(uuid4()), message, immediate=True)

    assert chat("Le tavor se trouve au-dessus du finel.")["personal_learning"]
    assert chat("Le finel est proche du tavor.")["personal_learning"]
    assert "au-dessous de" in chat("Où est le finel ?")["reply"]
    assert "près de" in chat("Le tavor est loin du finel ?")["reply"]
    assert not chat("Le tavor est loin du finel.")["personal_learning"]
    assert not chat("Le tavor est maintenant loin du finel ?")["personal_learning"]
    assert "près de" in chat("Où est le finel ?")["reply"]
    assert chat("Le tavor est maintenant loin du finel.")["personal_learning"]
    assert chat("Maintenant, le finel est au dessus du tavor.")["personal_learning"]
    answer = decide_live(ws,"read","Où se trouve le finel ?",False,None,False)["reply"]
    assert "au-dessus de" in answer and "loin de" in answer
    assert "au-dessous" not in answer and "près de" not in answer
    assert not chat("Le finel est désormais près du finel.")["personal_learning"]
    assert not chat("Le finel est désormais près du rolivo.")["personal_learning"]


def test_explicit_preferences_survive_corrections_without_provider_leak(tmp_path):
    from accelerated_brain import context, provider_context, knowledge
    ws = tmp_path / "private"
    initialize_workspace(ws)
    def chat(message, immediate=True):
        return converse(ws, str(uuid4()), message, immediate=immediate)

    assert "pas encore" in chat("Quelle est ma boisson préférée ?")["reply"]
    for msg in ("Ma boisson préférée est la nadine ?", "Ma boisson préférée est peut-être napal",
                "Ma boisson préférée est le", "Ma boisson préférée est vini ou vilo"):
        assert not chat(msg)["personal_learning"]
    lesson = "Ma boisson préférée, c'est la florelle."
    assert not chat(lesson, False)["personal_learning"]
    assert not decide_live(ws, "preview", lesson, False, None, False,
                           immediate=True, live_preview=True)["personal_learning"]
    assert not knowledge(ws, "")["preferences"]
    assert chat(lesson)["personal_learning"]
    assert not chat(lesson)["personal_learning"]
    assert "florelle" in decide_live(ws,"ask","Quelle boisson je préfère ?", False,None,False)["reply"]
    assert not chat("Ma boisson préférée est la lumine.")["personal_learning"]
    assert not chat("Ma boisson préférée est la lumine au lieu de la dravine.")["personal_learning"]
    assert decide_live(ws,"correct","Ma boisson préférée est la lumine au lieu de la florelle.",
                       False,None,False,immediate=True)["personal_learning"]
    with client_at(ws) as client:
        assert client.get("/recipe/knowledge").json()["preferences"] == [
            {"topic": "boisson", "value": "la lumine"}]
    assert "lumine" in chat("Rappelle-moi ma boisson favorite.")["reply"]
    assert "lumine" not in str(provider_context(context(ws)))
    with database(ws) as db:
        assert db.execute("SELECT COUNT(*) FROM preference_evidence").fetchone()[0] == 2
