from uuid import uuid4
import base64

from .test_accelerated_december import ws, client_at
from .test_scene_context import scene, badge
from accelerated_visual_recipe import teach_visual, recall_visual


def test_observation_pair(ws):
    with client_at(ws) as client:

        def encode(frame):
            return base64.b64encode(frame).decode()

        def request(text, old=None, displacement=22):
            payload = dict(
                request_id=str(uuid4()),
                message=text,
                visual=True,
                preview_frame=encode(scene(displacement)),
            )
            if old:
                payload["motion_start"] = encode(old)
            return client.post("/recipe/chat", json=payload)

        assert "petite forme" in request("Le plus petit ?").json()["reply"]
        assert (
            "semble avoir bougé"
            in request("Celui que je viens de déplacer ?", scene()).json()["reply"]
        )
        assert (
            "déplacement unique"
            in request("Celui qui a bougé ?", scene(), 0).json()["reply"]
        )
        assert request("Celui de droite ?", scene()).status_code == 422
        assert "profondeur" in request("Celui derrière l'autre ?").json()["reply"]


def test_mark_rejection_after_restart(ws):
    mask, surface = badge(False)
    teach_visual(ws, "revon", mask, confirmed=True, surface=surface)
    assert recall_visual(ws, *badge(False, 90))["candidate"] == "revon"
    assert not recall_visual(ws, *badge(True))["candidate"]


def block(yaw, scale=1, light=1, pattern=True, occlude=False, foreign=False):
    """Project two faces of a solid. No warp of a reference photograph."""
    import numpy as np
    import cv2
    from learning.visual_perception import perceive

    y, x = np.indices((192, 192))
    canvas = np.full((192, 192, 4), 255, np.uint8)
    if pattern:
        canvas[:, :, :3] = np.array(
            [
                [40, 110, 92],
                [140, 150, 129],
                [68, 80, 54],
                [207, 191, 173],
                [53, 44, 124],
                [114, 140, 45],
            ]
        )[(x // 6 + y // 6) % 6]
    layer = np.zeros_like(canvas)
    theta = np.deg2rad(yaw)
    c, s = np.cos(theta), np.sin(theta)

    def project(x, y, z):
        f = scale * 420 / (420 - x * s + z * c)
        return (round(96 + f * (x * c + z * s)), round(96 + f * y))

    def panel(left, right, color, top=-52, bottom=52):
        corners = [
            project(*[xx, yy, zz])
            for (xx, zz), yy in [
                (left, top),
                (right, top),
                (right, bottom),
                (left, bottom),
            ]
        ]
        cv2.fillConvexPoly(layer, np.array(corners), (*color, 255))

    panel((33, -10), (33, 10), (124, 20, 16))
    panel((-33, -10), (-33, 10), (124, 20, 16))
    panel((-33, -10), (33, -10), (204, 35, 17))
    panel(
        (-29, -10), (29, -10), (15, 40, 198) if not foreign else (16, 198, 45), -26, -8
    )
    if occlude:
        layer[:96, 123:] = 0
    mask = layer[:, :, 3] > 0
    canvas[mask, :3] = np.clip(layer[mask, :3] * light, 0, 255)
    return perceive(canvas.tobytes(), 192, 192)


def test_combined_held_out_projections(ws):
    from accelerated_visual_recipe import teach_visual_in_transaction
    from accelerated_brain import database

    with database(ws) as db:
        with db:
            for yaw in (-38, 0, 48):
                teach_visual_in_transaction(db, "miran", *block(yaw, pattern=False))
    targets = [
        (-28, 0.81, 0.76),
        (12, 1.12, 1.08),
        (23, 0.9, 0.88),
        (36, 1.04, 0.92),
        (44, 0.83, 1.07),
    ]
    answers = [
        recall_visual(ws, *block(angle, size, light, occlude=i == 3))["candidate"]
        for i, (angle, size, light) in enumerate(targets)
    ]
    unknown = [
        recall_visual(ws, *block(angle, size, light, foreign=True))["candidate"]
        for angle, size, light in targets
    ]
    print("projections", answers, "counterexamples", unknown)
    assert answers.count("miran") >= 4 and set(answers) <= {"miran", None}
    assert not any(unknown)


def test_support_conditional_and_depth_from_memory_only(ws):
    import numpy as np
    from .test_scene_context import regions, supported
    from .test_accelerated_december import say, decide_live
    from learning.visual_perception import perceive

    image = np.full((120, 120, 4), 241, np.uint8)
    image[18:79, 39:81] = (175, 23, 19, 255)
    mask, surface = perceive(image.tobytes(), 120, 120)
    teach_visual(ws, "volin", mask, confirmed=True, surface=surface)
    hand = decide_live(
        ws,
        "hand",
        "L'objet dans ma main ?",
        True,
        bytes((120, 120)) + supported(),
        True,
    )
    assert "volin" in hand["reply"] and "pas vérifier" in hand["reply"]
    check_depth(ws, ambiguous=True)


def test_taught_depth_if_two_unique_proposals(ws):
    check_depth(ws, ambiguous=False)


def check_depth(ws, ambiguous):
    from .test_scene_context import regions
    from .test_accelerated_december import say, decide_live

    for word, (mask, surface) in zip(["bemo", "nuvir"], regions(scene())):
        teach_visual(ws, word, mask, confirmed=True, surface=surface)

    def depth(key):
        return decide_live(ws, key, "Celui derrière l'autre ?", True, scene(), True)[
            "reply"
        ]

    assert "nuvir" not in depth("before")
    assert say(ws, "Bemo est devant nuvir.")["personal_learning"]
    if ambiguous:
        assert "nuvir" not in depth("ambiguous")
        return
    assert "nuvir" in depth("after") and "profondeur" in depth("again")


def test_neighbour_in_visual_chat(ws):
    with client_at(ws) as client:
        for relation, expected in (("à côté", "couleur"), ("à droite", "isoler")):
            response = client.post(
                "/recipe/chat",
                json=dict(
                    request_id=str(uuid4()),
                    message=f"Le truc rouge {relation} du bleu ?",
                    visual=True,
                    preview_frame=base64.b64encode(scene()).decode(),
                ),
            )
            assert expected in response.json()["reply"], response.text


def test_supervised_hand_movement_does_not_name_a_bystander(ws):
    import numpy as np
    from .test_scene_context import carried
    from learning.visual_perception import perceive

    image = np.full((120, 144, 4), 255, np.uint8)
    image[16:80, 28:67] = (195, 27, 13, 255)
    image[20:34, 42:51] = (215, 220, 17, 255)
    mask, surface = perceive(image.tobytes(), 144, 120)
    teach_visual(ws, "trevok", mask, confirmed=True, surface=surface)

    def frame(offset):
        return base64.b64encode(bytes((144, 120)) + carried(offset)).decode()

    with client_at(ws) as client:
        for index in (46, 0):
            body = dict(
                request_id=str(uuid4()),
                message="L’objet dans ma main ?",
                visual=True,
                motion_start=frame(0),
                preview_frame=frame(index),
            )
            result = client.post("/recipe/chat", json=body).json()
            assert ("trevok" in result["reply"]) == bool(index), result
            assert not result["visual_learned"]
            if index:
                assert "pas vérifier" in result["reply"]
