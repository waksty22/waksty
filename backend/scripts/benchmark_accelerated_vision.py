"""Depuis le dossier extrait. Mesure sur silhouettes et motifs procéduraux de test."""

import json
import math
import sys
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np

backend = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(backend), str(backend / "scripts")]
from accelerated_recipe_workspace import initialize_workspace
from accelerated_visual_recipe import (
    UnusableSilhouette,
    perceive,
    recall_visual,
    teach_visual_views,
)


def frame(angle=0, light=1.0, size=1.0, bg="plain", kind="reference", perspective=0):
    y, x = np.mgrid[0:128, 0:128]
    value = {
        "plain": np.full_like(x, 227),
        "gradient": 135 + x * 0.61 + y * 0.28,
        "stripes": 190 + 40 * ((x // 13) % 2),
        "dark": np.full_like(x, 19),
    }[bg]
    rgb = np.repeat(value[:, :, None], 3, axis=2).astype(np.uint8)

    def points(coords):
        arr = np.array(coords, dtype=float) - [46, 50]
        a = math.radians(angle)
        arr[:, 0] *= 1 - abs(perspective)
        arr[:, 1] += arr[:, 0] * perspective * 0.6
        arr = arr @ np.array([[math.cos(a), math.sin(a)], [-math.sin(a), math.cos(a)]])
        return np.rint(arr * 1.14 * size + 64).astype(np.int32)

    def poly(coords, colour):
        cv2.fillPoly(rgb, [points(coords)], colour)

    if kind != "empty":
        main = (165, 48, 38) if kind != "blue" else (42, 49, 164)
        hull = [
            (9, 31),
            (15, 29),
            (24, 38),
            (33, 35),
            (38, 23),
            (42, 23),
            (54, 39),
            (62, 44),
            (79, 49),
            (85, 56),
            (84, 65),
            (65, 70),
            (11, 70),
            (9, 60),
        ]
        if kind == "box":
            hull = [(9, 31), (85, 31), (85, 70), (9, 70)]
        if kind == "bottle":
            hull = [
                (36, 16),
                (55, 16),
                (55, 28),
                (66, 41),
                (66, 82),
                (28, 82),
                (28, 41),
                (36, 28),
            ]
        poly(hull, main)
        if kind not in {"bottle", "box"}:
            poly([(12, 62), (82, 59), (81, 64), (65, 68), (12, 68)], (46, 45, 41))
            if kind != "smooth":
                for i in range(3):
                    a, b = points([(35 + 4 * i, 39 + 3 * i), (43 + 4 * i, 33 + 3 * i)])
                    cv2.line(rgb, a, b, (42, 40, 44), 2)
            if kind == "mark":
                poly([(32, 42), (54, 46), (54, 58), (32, 58)], (161, 170, 170))
    return np.dstack(
        (
            np.clip(light * rgb, 0, 255).astype(np.uint8),
            np.full_like(x, 255, dtype=np.uint8),
        )
    ).tobytes()


with tempfile.TemporaryDirectory() as root:
    workspace = Path(root) / "recipe"
    initialize_workspace(workspace)
    lesson = teach_visual_views(
        workspace, "lunivo", [frame(a) for a in (-35, 0, 35)], 128, 128, confirmed=True
    )
    results = []
    for group, options in [
        (
            "angles",
            [dict(angle=a) for a in (-90, -40, -35, -15, 0, 10, 25, 35, 60, 90, 180)],
        ),
        ("distance", [dict(size=s) for s in (0.42, 0.65, 0.85, 1.1)]),
        ("exposure", [dict(light=f) for f in (0.6, 0.8, 1.15)]),
        ("background", [dict(bg=b) for b in ("gradient", "stripes", "dark")]),
        ("perspective", [dict(perspective=q) for q in (-0.35, -0.18, 0.12, 0.25, 0.4)]),
        (
            "different",
            [
                dict(kind=k)
                for k in ("empty", "box", "bottle", "blue", "smooth", "mark")
            ],
        ),
    ]:
        for case in options:
            img = frame(**case)
            start = time.perf_counter()
            try:
                mask, surface = perceive(img, 128, 128)
                matched = (
                    recall_visual(workspace, mask, surface)["candidate"] == "lunivo"
                )
                outcome = "similar" if matched else "abstain"
            except UnusableSilhouette as exc:
                outcome = exc.reason
            results.append(
                dict(
                    group=group,
                    case=case,
                    outcome=outcome,
                    ms=round(1000 * (time.perf_counter() - start), 1),
                )
            )
    print(
        json.dumps(
            {
                "synthetic": True,
                "version": (backend / "scripts/accelerated_revision.txt")
                .read_text()
                .strip(),
                "views": lesson["views_learned"],
                "samples": results,
            },
            indent=2,
        )
    )
