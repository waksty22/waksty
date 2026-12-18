"""Chappie owns decisions; a Live renderer cannot introduce its own answer."""
import asyncio
from pathlib import Path
import sys
from types import SimpleNamespace as NS

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from accelerated_brain import context, decide_live, history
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


@pytest.mark.parametrize("behavior", ["match", "changed", "bypass", "early"])
def test_voice_only_plays_brain_script(behavior):
    sent, calls = [], []
    expected = "Je vois, mais je ne connais pas son nom."
    audio = bytes(4800)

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

    async def decide(heard, visual):
        assert heard == "C’est quoi ?" and visual
        return {"reply": expected}

    receipt, spoken = asyncio.run(brain_directed_answer(Socket(), Session(), {}, decide))
    assert bool(receipt) == (behavior != "bypass")
    assert calls == ([expected] if behavior != "bypass" else [])
    assert spoken == (behavior == "match")
    assert sent == ([audio] if spoken else [])
