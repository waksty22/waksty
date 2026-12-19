"""The recipe only learns proposed labels from usable, supervised contours."""
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import accelerated_stream as stream
from accelerated_brain import context, decide_live
from accelerated_recipe_workspace import initialize_workspace
from accelerated_visual_recipe import spoken_object_label


def _frame(foreground):
    return bytes([32, 32] + [
        component
        for y in range(32)
        for x in range(32)
        for component in ((0, 0, 0, 255) if foreground(x, y) else (255, 255, 255, 255))
    ])


@pytest.mark.parametrize("phrase", ["Ce sont des chaussures.", "Ça c’est des chaussures.", "C'est les chaussures."])
def test_accepts_explicit_plural_but_not_mentions(phrase):
    assert spoken_object_label(phrase) == "chaussures"
    for nonlesson in ("Tu vois des chaussures.", "Chaussures", "Ce sont des chaussures ?", "Ce sont des chaussures rouges."):
        assert spoken_object_label(nonlesson) is None


def test_separates_missing_bad_unknown_and_learned_visual_information(tmp_path):
    ws = tmp_path / "recipe"
    initialize_workspace(ws)
    flat = _frame(lambda x, y: False)
    valid = _frame(lambda x, y: 7 <= x < 25 and 8 <= y < 24)
    assert "pas d’image récente" in decide_live(ws, "stale", "Que vois-tu ?", True, None, True)["reply"]
    assert "ne distingue pas la forme" in decide_live(ws, "flat", "Que vois-tu ?", True, flat, True)["reply"]
    assert "je ne sais pas comment ça s’appelle" in decide_live(ws, "unknown", "Que vois-tu ?", True, valid, True)["reply"]
    for key, frame in (("bad-teach", flat), ("missing-teach", None), ("short-teach", b"\x01")):
        result = decide_live(ws, key, "Ce sont des chaussures.", False, frame, True)
        assert not result["visual_learned"] and not result["personal_learning"]
        assert "Je ne l’ai pas appris" in result["reply"]
    assert "chaussures" not in str(context(ws)["taught_facts"])
    assert "chaussures" not in context(ws)["personal_visual_labels"]
    learned = decide_live(ws, "good-teach", "Ce sont des chaussures.", False, valid, True)
    assert learned["visual_learned"] and learned["personal_learning"]
    assert "chaussures" in decide_live(ws, "known", "Que vois-tu ?", True, valid, True)["reply"]


def test_arbitrary_label_one_experience_survives_new_view_and_isolation(tmp_path):
    ws = tmp_path / "recipe"
    other = tmp_path / "other"
    initialize_workspace(ws)
    initialize_workspace(other)
    # A chair-like connected silhouette, not a bird.
    def chair(x, y):
        return ((8 <= x < 12 and 5 <= y < 25)
                or (8 <= x < 24 and 15 <= y < 19)
                or (20 <= x < 24 and 15 <= y < 25))
    first = _frame(chair)
    shifted = _frame(lambda x, y: chair(x - 2, y - 1))
    assert "je ne sais pas" in decide_live(ws, "before", "Que vois-tu ?", True, first, True)["reply"]
    taught = decide_live(ws, "teach", "C'est un perroquet.", False, first, True)
    assert taught["visual_learned"] and taught["personal_learning"]
    # Each call reopens the isolated persistent workspace.
    result = decide_live(ws, "new-view", "Que vois-tu ?", True, shifted, True)
    assert "perroquet" in result["reply"]
    assert not result["personal_learning"]
    assert "je ne sais pas" in decide_live(other, "isolated", "Que vois-tu ?", True, shifted, True)["reply"]
    assert not context(other)["personal_visual_labels"]


def test_visual_lesson_with_corner_shadow_and_changed_background(tmp_path):
    ws = tmp_path / "recipe"
    initialize_workspace(ws)
    def image(background, foreground):
        return bytes([32, 32] + [component
            for y in range(32) for x in range(32)
            for component in ((foreground, foreground, foreground, 255)
                if 8 <= x < 24 and 12 <= y < 22 else
                (background - 20, background - 20, background - 20, 255)
                if x == 0 and y == 0 else (background, background, background, 255))])
    first = image(240, 40)
    second = image(180, 60)
    learned = decide_live(ws, "shadow-teach", "C'est un zibou.", False, first, True)
    assert learned["visual_learned"]
    result = decide_live(ws, "shadow-recall", "Que vois-tu ?", True, second, True)
    assert "zibou" in result["reply"]
    assert not result["personal_learning"]


def test_shared_shape_recall_after_half_turn(tmp_path):
    ws = tmp_path / "recipe"
    initialize_workspace(ws)
    def shape(x, y):
        return (7 <= x < 12 and 6 <= y < 25) or (7 <= x < 25 and 20 <= y < 25)
    first = _frame(shape)
    rotated = _frame(lambda x, y: shape(31-x, 31-y))
    different = _frame(lambda x, y: 7 <= x < 25 and 6 <= y < 25)
    assert decide_live(ws, "rotation-teach", "C'est un zibou.", False, first, True)["visual_learned"]
    assert "zibou" in decide_live(ws, "rotation-recall", "Que vois-tu ?", True, rotated, True)["reply"]
    assert "je ne sais pas" in decide_live(ws, "rotation-negative", "Que vois-tu ?", True, different, True)["reply"]


@pytest.mark.parametrize("timing", ["during", "off", "after"])
def test_spoken_lesson_uses_only_the_current_turn_camera_frame(tmp_path, monkeypatch, timing):
    workspace = tmp_path / "recipe"
    initialize_workspace(workspace)
    flat = _frame(lambda x, y: False)
    shape = _frame(lambda x, y: (7 <= x < 12 and 6 <= y < 25)
                   or (7 <= x < 25 and 20 <= y < 25))
    distractor = _frame(lambda x, y: 7 <= x < 25 and 6 <= y < 25)
    jpeg = b"\xff\xd8fake-camera-frame\xff\xd9"
    attached = iter([jpeg, flat, jpeg, shape])
    steps = [{"bytes": bytes(3200)}]
    if timing != "after":
        steps.append({"text": "eyes"})
    if timing == "off":
        steps.append({"text": "eyes-off"})
    steps.append({"text": "end"})
    events = iter(steps)
    sent, controls, clock = [], iter(["eyes", "start"]), [100.0]
    remaining = [1]

    class Socket:
        async def receive(self):
            ev = next(events)
            if ev.get("text") == "eyes":
                clock[0] += 1.1
            return {"type": "websocket.receive", **ev}

        async def receive_text(self):
            return next(controls)

        async def receive_bytes(self):
            return next(attached)

        async def send_json(self, event):
            sent.append(event)

    class Session:
        async def send_realtime_input(self, **payload):
            pass

    @asynccontextmanager
    async def connect(_memory):
        yield Session()

    connect.brain_directed = True

    async def answer_after_capture(_ws, _session, _metrics, control, *, decide):
        if timing == "after":
            clock[0] += 1.1
            await control("eyes")
        reply = await decide("Ce que tu vois, c’est un naviro.", False)
        return reply, False

    monkeypatch.setattr(stream, "perf_counter", lambda: clock[0])
    monkeypatch.setattr(stream, "interruptible_answer", answer_after_capture)
    asyncio.run(stream.bridge(Socket(), workspace, connect, lambda: remaining[0],
                              lambda: remaining.__setitem__(0, 0), continuous_eyes=True))

    completion = next(event for event in sent if event["type"] == "complete")
    assert completion["visual_learned"] == (timing == "during")
    assert ("naviro" in context(workspace)["personal_visual_labels"]) == (timing == "during")
    if timing == "during":
        matched = decide_live(workspace, "camera-timed-match", "Que vois-tu ?", True, shape, True)
        rejected = decide_live(workspace, "camera-timed-other", "Que vois-tu ?", True, distractor, True)
        assert "naviro" in matched["reply"]
        assert "naviro" not in rejected["reply"]
