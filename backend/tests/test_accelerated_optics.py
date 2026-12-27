"""Fresh orientations, new lighting seeds, no training on the test frames."""

import cv2
import numpy as np
import pytest

from .test_accelerated_clutter import tool, TRAIN, ws
from accelerated_visual_recipe import (
    teach_visual,
    teach_visual_views,
    recall_visual,
    perceive,
    UnusableSilhouette,
)
from accelerated_brain import knowledge


def test_new_orientations_with_negative_controls(ws):
    teach_visual_views(ws, "kalira", [tool(a) for a in TRAIN], 192, 192, confirmed=True)
    rng = np.random.default_rng(8923)
    samples = [
        (
            yaw,
            rng.integers(-12, 13),
            rng.integers(-18, 19),
            rng.uniform(0.73, 1.12),
            rng.uniform(0.73, 0.99),
        )
        for yaw in range(-41, 50, 4)
    ]
    results = {}
    for mode in ("original", "badge", "body", "empty"):
        matches = []
        for i, p in enumerate(samples):
            assert p[0] not in TRAIN
            b = tool(*p, seed=17001 + i, occlusion=i % 4, variant=mode)
            try:
                view = perceive(b, 192, 192)
                result = recall_visual(ws, *view)
                if result["candidate"]:
                    assert result["candidate"] == "kalira"
                    matches.append(i)
            except UnusableSilhouette:
                continue
        results[mode] = matches
    assert len(results["original"]) >= 16, results
    assert not any(results[key] for key in ("badge", "body", "empty")), results


def test_legacy_texture_and_blur_gate(ws):
    raw = tool(0)
    mask, surface = perceive(raw, 192, 192)
    assert len(surface) == 320
    blurred = cv2.GaussianBlur(
        np.frombuffer(raw, np.uint8).reshape(192, 192, 4), (0, 0), 4
    ).tobytes()
    with pytest.raises(UnusableSilhouette, match="blurred"):
        teach_visual_views(ws, "kalira", [raw, blurred], 192, 192, confirmed=True)
    assert not knowledge(ws, "kalira")["views"]
    teach_visual(ws, "kalira", mask, surface=surface[:315], confirmed=True)
    assert recall_visual(ws, mask, surface)["candidate"] == "kalira"
    assert (
        recall_visual(ws, *perceive(tool(0, variant="badge"), 192, 192))["candidate"]
        is None
    )


def test_marked_views_use_same_recognizer_on_two_databases(ws, tmp_path):
    from accelerated_brain import database
    from accelerated_recipe_workspace import initialize_workspace
    from learning.language import record_heard_word, advance_word
    from learning.shape_memory import teach_view

    normal = tmp_path / "progressive"
    initialize_workspace(normal)
    mask, s = perceive(tool(0), 192, 192)
    with database(normal) as db:
        record_heard_word(db, "creator", "moldéa")
        advance_word(db, "creator", "moldéa", "imitated")
        from learning.sensory import record_observation, associate_word_with_observation
        from world.world_model import upsert_world_entity

        with pytest.raises(ValueError, match="imité"):
            teach_view(
                db, "creator", "moldéa", mask, s, "Objet supervisé", approved=True
            )
        obs = record_observation(db, "creator", "vision", "moldéa", "supervised_object")
        associate_word_with_observation(
            db, "creator", "moldéa", obs["observation_id"], "Exemple supervisé"
        )
        upsert_world_entity(
            db, "creator", "object:moldéa", "object", {"label": "moldéa"}, "confirmed"
        )
        teach_view(db, "creator", "moldéa", mask, s, "Objet supervisé", approved=True)
        db.commit()
    assert recall_visual(ws, mask, s)["candidate"] is None
    teach_visual(ws, "zindore", mask, surface=s, confirmed=True)
    for folder, label in [(ws, "zindore"), (normal, "moldéa")]:
        assert recall_visual(folder, *perceive(tool(2), 192, 192))["candidate"] == label
        assert (
            recall_visual(folder, *perceive(tool(2, variant="badge"), 192, 192))[
                "candidate"
            ]
            is None
        )
