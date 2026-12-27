"""Chappie owns decisions; a Live renderer cannot introduce its own answer."""
import asyncio
from pathlib import Path
import sys
from types import SimpleNamespace as NS

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from accelerated_brain import context, converse, decide_live, history
from accelerated_recipe_workspace import initialize_workspace
from accelerated_stream import brain_directed_answer


def anchor():
    side = 32
    pixels = bytearray()
    for y in range(side):
        for x in range(side):
            c = 0 if 8 <= x < 24 and 6 <= y < 25 else 255
            pixels.extend((c, c, c, 255))
    return bytes((side, side)) + pixels


def test_brain_starts_empty_and_only_names_after_lesson(tmp_path):
    ws = tmp_path / "recipe"
    initialize_workspace(ws)
    frame = anchor()
    first = decide_live(ws, "first", "C’est quoi ?", True, frame, True)
    assert "je ne sais pas" in first["reply"]
    assert context(ws)["taught_facts"] == []
    lesson = decide_live(ws, "lesson", "Ça, c’est un naviro.", False, frame, True)
    assert lesson["visual_learned"]
    assert context(ws)["taught_facts"] == ["Ça, c’est un naviro."]
    after = decide_live(ws, "after", "Et maintenant ?", True, frame, True)
    assert "naviro" in after["reply"]
    assert "naviro" not in decide_live(ws, "off", "Et ça ?", True, frame, False)["reply"]
    assert "naviro" in history(ws)[-3]["content"]


@pytest.mark.parametrize("behavior", ["match", "changed", "bypass", "early", "silent"])
def test_voice_only_plays_brain_script(behavior):
    sent, calls = [], []
    expected = "Je vois, mais je ne connais pas son nom."
    audio = bytes(4800) if behavior=="silent" else b"\x00\x05\x00\xfb"*1200

    def event(*, heard="", said="", pcm=None, done=False, call=None):
        return NS(
            data=pcm, tool_call=call, server_content=NS(
                interrupted=False, turn_complete=done,
                input_transcription=NS(text=heard), output_transcription=NS(text=said)
            )
        )

    class Socket:
        async def send_bytes(self, data):
            sent.append(data)

    class Session:
        async def send_tool_response(self, *, function_responses):
            calls.append(function_responses.response["texte"])

        async def receive(self):
            if behavior == "bypass":
                yield event(heard="C’est quoi ?", said="Des baskets.", pcm=audio, done=True)
                return
            if behavior == "early":
                yield event(said="Des baskets.", pcm=audio)
            yield event(heard="C’est quoi ?", call=NS(function_calls=[
                NS(id="t", name="reponse_de_chappie", args={"vision": True})
            ]))
            said = "Des baskets." if behavior == "changed" else expected
            assert not sent
            yield event(said=said, pcm=audio, done=True)

    async def decide(heard, visual, reformulation=None, *, preview=False):
        assert heard == "C’est quoi ?" and visual
        return {"reply": expected}

    receipt, spoken = asyncio.run(brain_directed_answer(Socket(), Session(), {}, decide))
    assert bool(receipt) == (behavior != "bypass")
    assert calls == ([expected] if behavior != "bypass" else [])
    if behavior == "silent":
        assert receipt["audio_reason"] == "provider_silent_audio"
        assert receipt["reply"] == expected
    assert spoken == (behavior == "match")
    assert sent == ([audio] if spoken else [])


@pytest.mark.parametrize("offer,confirmation_channel", [
    ("Je m’appelle Maël.", "voice"), ("Noura, c’est mon prénom.", "chat"),
])
def test_identity_learning_uses_same_brain_in_live_and_chat(tmp_path, offer, confirmation_channel):
    ws = tmp_path / "recipe"
    initialize_workspace(ws)

    # A provider vision hint must not suppress a clear introduction.
    proposal = decide_live(ws, "offer", offer, True, None, False)
    assert "je confirme" in proposal["reply"]
    assert not proposal["personal_learning"]

    if confirmation_channel == "voice":
        result = decide_live(ws, "yes", "Oui.", False, None, False)
    else:
        result = converse(ws, "yes", "Oui.")
    assert result["personal_learning"]
    name = "Maël" if confirmation_channel == "voice" else "Noura"

    assert name in converse(ws, "chat-recall", "Quel est mon prénom ?")["reply"]
    assert name in decide_live(ws, "voice-recall", "Comment je m’appelle ?", False, None, False)["reply"]


@pytest.mark.parametrize("early,late,should_learn", [
    ("", "Ça c’est un naviro.", True),
    ("Ça c’est un naviro", " bleu.", False),
])
def test_split_input_transcript_cannot_teach_from_prefix(tmp_path, early, late, should_learn):
    workspace = tmp_path / "recipe"
    initialize_workspace(workspace)
    sent, accepted = [], []

    def event(heard, *, call=None, done=False, audio=None, said=""):
        return NS(
            data=audio, tool_call=call, server_content=NS(
                interrupted=False, turn_complete=done,
                input_transcription=NS(text=heard), output_transcription=NS(text=said),
            ),
        )

    class Socket:
        async def send_bytes(self, data):
            sent.append(data)

    class Session:
        script = ""

        async def send_tool_response(self, *, function_responses):
            self.script = function_responses.response["texte"]

        async def receive(self):
            yield event(early, call=NS(function_calls=[
                NS(id="t", name="reponse_de_chappie", args={"vision": False})
            ]))
            # Gemini can already render the provisional text. A stale
            # acknowledgement must never reach the browser's audio queue.
            if self.script:
                yield event("", audio=bytes(4800), said=self.script)
            yield event(late, done=True)

    async def decide(heard, visual, reformulation=None, *, preview=False):
        if not preview:
            accepted.append(heard)
        answer = decide_live(workspace, "late-camera-lesson", heard, visual, anchor(), True, live_preview=preview)
        if preview:
            assert not context(workspace)["personal_visual_labels"]
        return answer

    result, spoken = asyncio.run(brain_directed_answer(Socket(), Session(), {}, decide))
    assert bool(result["visual_learned"]) == should_learn
    assert (context(workspace)["personal_visual_labels"] == ["naviro"]) == should_learn
    assert accepted == [early + late]
    assert not spoken and not sent


@pytest.mark.parametrize("finalized", [True, False])
def test_explicit_unfinished_input_cannot_commit_or_speak(tmp_path, finalized):
    from google.genai.types import Transcription

    workspace = tmp_path / "recipe"
    initialize_workspace(workspace)

    class Session:
        async def send_tool_response(self, *, function_responses):
            self.reply = function_responses.response["texte"]

        async def receive(self):
            yield NS(data=None, tool_call=NS(function_calls=[
                NS(id="t", name="reponse_de_chappie", args={"vision": True})
            ]), server_content=NS(
                interrupted=False, turn_complete=False, output_transcription=None,
                input_transcription=Transcription(text="Ça, c’est un félinor.", finished=False)))
            yield NS(data=b"\x00\x05\x00\xfb"*60, tool_call=None, server_content=NS(
                interrupted=False, turn_complete=True, output_transcription=NS(text=self.reply),
                input_transcription=Transcription(finished=True) if finalized else None))

    sent = []

    async def send(data):
        sent.append(data)

    async def decide(heard, visual, reformulation=None, *, preview=False):
        return decide_live(workspace, "turn", heard, visual, anchor(), True, live_preview=preview)

    receipt, spoken = asyncio.run(brain_directed_answer(NS(send_bytes=send), Session(), {}, decide))
    assert bool(receipt) == spoken == bool(sent) == finalized
    assert len(history(workspace)) == (2 if finalized else 0)
    assert context(workspace)["personal_visual_labels"] == (["félinor"] if finalized else [])


@pytest.mark.parametrize("late", [False, True])
def test_final_marker_not_reused_for_later_input_or_partial_output(late):
    writes = []
    sent = []

    class Session:
        async def send_tool_response(self, *, function_responses):
            self.approved = function_responses.response["texte"]

        async def receive(self):
            yield NS(data=None,tool_call=NS(function_calls=[
                NS(id="q",name="reponse_de_chappie",args={"vision":False})]),
                server_content=NS(interrupted=False,turn_complete=False,
                    input_transcription=NS(text="Je m’appelle Nolio",finished=True),
                    output_transcription=None))
            yield NS(data=bytes(240),tool_call=None,server_content=NS(
                interrupted=False,turn_complete=True,
                input_transcription=NS(text=" mais",finished=None) if late else None,
                output_transcription=NS(text=self.approved,finished=late)))

    async def decide(text, visual, reformulation=None, *, preview=False):
        if not preview:
            writes.append(text)
        return {"reply":"Prénom retenu."}

    async def send(audio):
        sent.append(audio)

    receipt, spoken = asyncio.run(brain_directed_answer(NS(send_bytes=send), Session(), {}, decide))
    assert not spoken and not sent
    assert writes == ([] if late else ["Je m’appelle Nolio"])
    if late:
        assert receipt is None
    else:
        assert receipt["audio_reason"]=="provider_partial_output"


def test_output_seal_cannot_cover_a_later_unfinished_clause():
    calls = []

    class Session:
        async def send_tool_response(self, *, function_responses):
            assert function_responses.response["texte"] == "Je retiens ce mot."

        async def receive(self):
            yield NS(data=None, tool_call=NS(function_calls=[
                NS(id="q", name="reponse_de_chappie", args={"vision": False})]),
                server_content=NS(interrupted=False,turn_complete=False,
                    input_transcription=NS(text="Une question",finished=True),
                    output_transcription=None))
            for part,final in [("Je retiens", True), (" ce mot.", None)]:
                yield NS(data=bytes(240),tool_call=None,server_content=NS(
                    interrupted=False,turn_complete=final is None,input_transcription=None,
                    output_transcription=NS(text=part,finished=final)))

    async def decide(text, visual, reformulation=None, *, preview=False):
        calls.append(preview)
        return {"reply":"Je retiens ce mot."}

    async def send(data):
        pytest.fail("Unsealed audio must not play")

    receipt, played = asyncio.run(brain_directed_answer(NS(send_bytes=send), Session(), {}, decide))
    assert calls == [True, False]
    assert not played and receipt["audio_reason"] == "provider_partial_output"


def test_provider_eof_before_final_response_discards_audio_and_previews(tmp_path):
    workspace = tmp_path / "recipe"
    initialize_workspace(workspace)
    recovery = {}

    class Session:
        async def send_tool_response(self, *, function_responses):
            self.answer = function_responses.response["texte"]

        async def receive(self):
            yield NS(data=None, tool_call=NS(function_calls=[
                NS(id="q", name="reponse_de_chappie", args={"vision":False})]),
                server_content=NS(interrupted=False, turn_complete=False,
                    input_transcription=NS(text="Je m’appelle Soreva.",finished=True),
                    output_transcription=None))
            yield NS(data=b"ab"*100,tool_call=None,server_content=None)

    async def decide(text, visual, reformulation=None, *, preview=False):
        assert preview
        return decide_live(workspace,"eof",text,visual,None,False,immediate=True,live_preview=True)

    receipt, played = asyncio.run(brain_directed_answer(NS(), Session(), {}, decide, recovery))
    assert not played and receipt is None
    assert recovery == {"reason":"provider_ended","draft":"Je m’appelle Soreva."}
    assert not history(workspace)
