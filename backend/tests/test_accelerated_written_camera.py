"""The authenticated written turn attaches one local preview without Gemini."""
from base64 import b64encode
from pathlib import Path
import sys
from uuid import uuid4

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from accelerated_brain import context, history, database
from accelerated_recipe_api import create_recipe_app
from accelerated_recipe_environment import build_environment
from accelerated_recipe_workspace import initialize_workspace


def test_written_preview_before_and_after_one_lesson(tmp_path):
    workspace = tmp_path / "recipe"
    initialize_workspace(workspace)
    env = build_environment(workspace, {})
    env["CHAPPIE_PROFILE"] = "ultra_intelligent_recipe"
    hdr = {"Authorization": "Bearer " + env["CHAPPIE_API_TOKEN"]}
    image = bytearray((32, 32))
    for y in range(32):
        for x in range(32):
            color = 0 if 7 <= x < 25 and 8 <= y < 24 else 255
            image.extend([color] * 3 + [255])
    frame = b64encode(image).decode("ascii")

    def send(client, msg, **options):
        return client.post("/recipe/chat", headers=hdr, json={
            "message": msg, "request_id": str(uuid4()), **options
        })

    with TestClient(create_recipe_app(env, None)) as client:
        assert "Salut" in send(client, "Bonjour").json()["reply"]
        assert send(client, "Ce sont des bottes.", preview_frame=frame).status_code == 422
        assert send(client, "Que vois-tu ?", visual=True, preview_frame="PA==").status_code == 422
        assert send(client, "Oui", previous="essai", visual=True).status_code == 422
        for phrase in ("Ça, ce sont des narvèles ?", "Ça, ce ne sont pas des narvèles."):
            assert not send(client, phrase, visual=True, preview_frame=frame).json()["personal_learning"]
        key = str(uuid4())
        query = dict(visual=True, preview_frame=frame, request_id=key)
        unknown = send(client, "Que vois-tu ?", **query).json()
        assert "je ne sais pas" in unknown["reply"] and not unknown["personal_learning"]
        taught = send(client, "Ce que tu vois, ce sont des narvèles.", visual=True,
                      preview_frame=frame).json()
        assert taught["visual_learned"] and "narvèles" in taught["reply"]
        # Retry after learning returns the original decision, without storing the image.
        assert send(client, "Que vois-tu ?", **query).json() == unknown
        image[2] = 238
        query["preview_frame"] = b64encode(image).decode()
        assert send(client, "Que vois-tu ?", **query).status_code == 409
        assert "narvèles" in send(client, "Comment ça s’appelle ?", visual=True, preview_frame=frame).json()["reply"]
        assert "pas d’image récente" in send(client, "Que vois-tu ?", visual=True).json()["reply"]
        assert "narvèles" not in send(client, "Que vois-tu ?").json()["reply"]
    assert {turn["channel"] for turn in history(workspace)} == {"chat"}
    assert context(workspace)["taught_facts"] == ["Ce que tu vois, ce sont des narvèles."]
    with database(workspace) as db:
        assert not db.execute("SELECT 1 FROM sensory_observations WHERE modality='audio'").fetchone()
