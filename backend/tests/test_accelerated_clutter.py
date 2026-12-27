"""Independent pinhole projections of a synthetic tool, never a physical validation."""

from math import cos, sin, radians
import cv2
import numpy as np
from .test_accelerated_december import ws
from accelerated_visual_recipe import teach_visual_views, recall_visual
from learning.visual_perception import perceive, UnusableSilhouette


def tool(
    yaw, pitch=0, roll=0, gain=1, scale=1, seed=None, occlusion=0, variant="original"
):
    rng = np.random.default_rng(seed)
    y, x = np.indices((192, 192))
    image = np.full((192, 192, 3), 227, np.uint8)
    if seed is not None:
        # Non-periodic cool mottled worktop with a cast shadow.
        pigments = np.array(
            [
                [102, 105, 149],
                [133, 162, 165],
                [148, 185, 173],
                [92, 115, 131],
                [139, 128, 172],
                [66, 108, 102],
            ],
            np.uint8,
        )
        pattern = rng.integers(0, len(pigments), (17, 19))
        image = cv2.resize(
            pigments[pattern], (192, 192), interpolation=cv2.INTER_LINEAR
        )
        image = np.clip(
            image * (0.76 + 0.23 * (x > y - 8))[:, :, None]
            + rng.normal(0, 3, image.shape),
            0,
            255,
        ).astype(np.uint8)
    layer = np.zeros((192, 192, 4), np.uint8)
    a, b, c = map(radians, (yaw, pitch, roll))

    def project(p):
        u, v, w = p
        u, w = u * cos(a) + w * sin(a), w * cos(a) - u * sin(a)
        v, w = v * cos(b) - w * sin(b), w * cos(b) + v * sin(b)
        s = scale * 375 / (375 + w)
        return (
            round(96 + s * (u * cos(c) - v * sin(c))),
            round(96 + s * (v * cos(c) + u * sin(c))),
        )

    def solid(contour, z, color):
        faces = []
        for start, end in zip(contour, contour[1:] + contour[:1]):
            side = [(*start, z), (*end, z), (*end, -z), (*start, -z)]
            faces.append((sum(p[2] * cos(a) - p[0] * sin(a) for p in side), side))
        for _, side in sorted(faces, reverse=True):
            cv2.fillPoly(
                layer,
                [np.array(list(map(project, side)))],
                (*(int(t * 0.78) for t in color), 255),
            )
        cv2.fillPoly(
            layer, [np.array([project((*q, -z)) for q in contour])], (*color, 255)
        )

    if variant != "empty":
        solid([(-68, -43), (-34, -43), (-34, -25), (-68, -25)], 9, (55, 38, 12))
        solid(
            [
                (-39, -52),
                (36, -52),
                (48, -44),
                (48, -20),
                (35, -11),
                (17, -11),
                (26, 35),
                (36, 39),
                (36, 55),
                (-11, 55),
                (-11, 39),
                (0, 34),
                (-9, -12),
                (-40, -17),
            ],
            14,
            (211, 53, 18) if variant != "body" else (12, 188, 30),
        )
        solid(
            [(-16, -42), (30, -42), (30, -24), (-16, -24)],
            15,
            (243, 187, 14) if variant != "badge" else (24, 35, 235),
        )
        for i in range(3):
            u = -27 - 4 * i
            solid([(u, -41), (u + 2, -41), (u + 2, -27), (u, -27)], 15, (64, 22, 18))
        if occlusion:
            layer[60 : 60 + occlusion, 100:, :] = 0
        mask = layer[:, :, 3] > 0
        rgb = layer[:, :, :3].astype(float) * gain
        if seed is not None:
            rgb *= np.where((x + 1.6 * y > 203)[:, :, None], 0.87, 1)
            rgb += np.where((abs(2 * x - y - 110) < 2)[:, :, None], 49, 0)
        image[mask] = np.clip(rgb[mask], 0, 255).astype(np.uint8)
    return cv2.cvtColor(image, cv2.COLOR_RGB2RGBA).tobytes()


TRAIN = (-44, 0, 45)
HELD = [
    (-32, 5, 8, 0.95, 0.8),
    (-22, -7, -13, 0.8, 0.96),
    (-9, 6, 9, 1.08, 0.72),
    (8, -8, -6, 0.82, 0.92),
    (19, 9, 14, 1.1, 0.86),
    (31, -6, 9, 0.86, 0.92),
    (38, 5, -12, 1.06, 0.81),
    (51, -7, 8, 0.93, 0.9),
]


def run_bank(ws):
    receipt = teach_visual_views(
        ws, "zomira", [tool(a) for a in TRAIN], 192, 192, confirmed=True
    )
    assert receipt["views_learned"] >= 2
    results = {}
    for variant in ["original", "body", "badge", "empty"]:
        results[variant] = []
        for i, params in enumerate(HELD):
            assert params[0] not in TRAIN
            try:
                view = perceive(
                    tool(
                        *params, seed=7200 + i, variant=variant, occlusion=2 * (i % 3)
                    ),
                    192,
                    192,
                )
                response = recall_visual(ws, *view)
                results[variant].append(response["candidate"] or "abstain")
            except UnusableSilhouette as exc:
                results[variant].append(exc.reason)
    return results


def test_projected_tool_on_irregular_surface(ws):
    results = run_bank(ws)
    assert results["original"].count("zomira") >= 4, results
    assert all("zomira" not in results[k] for k in ("body", "badge", "empty")), results


def test_gap_is_never_an_automatic_merge(ws):
    import pytest
    from accelerated_visual_recipe import recall_scene, separated_views
    from accelerated_brain import decide_live

    # Cut a thin seam in the shaft of a machined silhouette.
    image = np.full((128, 128, 3), 202, np.uint8)
    gold = (176, 117, 43)
    cv2.circle(image, (35, 61), 21, gold, -1)
    cv2.circle(image, (32, 61), 9, (202, 202, 202), -1)
    cv2.rectangle(image, (47, 53), (111, 64), gold, -1)
    cv2.line(image, (48, 56), (108, 56), (74, 45, 24), 2)
    for x, h in [(63, 11), (72, 9), (83, 14), (93, 8), (103, 12)]:
        cv2.rectangle(image, (x, 64), (x + 6, 64 + h), gold, -1)

    def frame(gap):
        copy = image.copy()
        copy[:, 71 : 71 + gap] = 202
        return cv2.cvtColor(copy, cv2.COLOR_RGB2RGBA).tobytes()

    from accelerated_visual_recipe import teach_visual

    mask, surface = perceive(frame(0), 128, 128)
    teach_visual(ws, "brisane", mask, confirmed=True, surface=surface)
    for gap in (1, 12):
        data = frame(gap)
        with pytest.raises(UnusableSilhouette):
            perceive(data, 128, 128)
        views = separated_views(data, 128, 128)
        result = recall_scene(ws, views, data, 128, 128)
        assert len(result["regions"]) == 2
        assert result.get("fragment_candidate") == ("brisane" if gap == 1 else None)
        answer = decide_live(
            ws, str(gap), "C'est quoi ça ?", True, bytes([128, 128]) + data, True
        )
        assert not answer["personal_learning"]
        if gap == 1:
            assert (
                answer["vision"]["recognition"] == "ambiguous"
                and "brisane" in answer["reply"]
            )


def test_reserved_orientations_with_combined_changes(ws):
    """Second, fixed sample. Record refusals rather than changing thresholds."""
    from time import perf_counter

    rng = np.random.default_rng(411)
    samples = [
        (
            yaw,
            rng.integers(-12, 13),
            rng.integers(-18, 19),
            rng.uniform(0.73, 1.12),
            rng.uniform(0.73, 0.99),
        )
        for yaw in range(-46, 49, 4)
    ]
    teach_visual_views(ws, "zomira", [tool(a) for a in TRAIN], 192, 192, confirmed=True)
    for mode in ("original", "badge", "body", "empty"):
        times = []
        matched = 0
        for i, p in enumerate(samples):
            assert p[0] not in TRAIN
            data = tool(*p, seed=217 + i, occlusion=i % 4, variant=mode)
            t = perf_counter()
            try:
                view = perceive(data, 192, 192)
                result = recall_visual(ws, *view)
                assert result["candidate"] in (None, "zomira")
                matched += int(result["candidate"] is not None)
            except UnusableSilhouette:
                pass
            times.append((perf_counter() - t) * 1000)
        print(
            mode,
            "proposed",
            matched,
            "refused",
            len(samples) - matched,
            "ms p50/p95",
            np.percentile(times, [50, 95]),
        )
        if mode == "original":
            assert matched >= 14
        else:
            assert matched == 0


def test_quiet_gradient_recovers_modest_contrast_without_inventing_shape():
    import pytest
    y, x = np.indices((128, 128))
    background = np.repeat((120 + x // 8 + y // 16).astype(np.uint8)[:, :, None], 3, axis=2)
    def frame(image):
        return cv2.cvtColor(image, cv2.COLOR_RGB2RGBA).tobytes()
    with pytest.raises(UnusableSilhouette):
        perceive(frame(background), 128, 128)
    image = background.copy()
    image[38:90, 43:85] += 28
    rows, _ = perceive(frame(image), 128, 128)
    mask = np.array([list(row) for row in rows]) == "1"
    expected = np.zeros((128, 128), dtype=bool)
    expected[38:90, 43:85] = True
    assert (mask & expected).sum() / (mask | expected).sum() > .95
    image[38:90, 43:85] = background[38:90, 43:85] + 8
    # The gradient model itself must not promote a tiny lighting difference.
    from learning.visual_perception import _gradient_background
    assert not _gradient_background(image, 128, 128).any()


def test_quiet_gradient_two_objects_remain_separate():
    import pytest
    from learning.visual_perception import separated_views
    y, x = np.indices((128, 128))
    background = np.repeat((120 + x // 8 + y // 16).astype(np.uint8)[:, :, None], 3, axis=2)
    image = background.copy()
    image[35:85, 15:43] += 28
    image[40:90, 80:108] += 29
    data = cv2.cvtColor(image, cv2.COLOR_RGB2RGBA).tobytes()
    with pytest.raises(UnusableSilhouette, match="multiple_shapes"):
        perceive(data, 128, 128)
    views = separated_views(data, 128, 128)
    assert len(views) == 2
    for (rows, _), (left, right) in zip(views, ((15, 43), (80, 108))):
        mask = np.array([list(row) for row in rows]) == "1"
        assert mask.sum() >= 1300
        assert not mask[:, :left].any()
        assert not mask[:, right:].any()


def test_marker_grid_extreme_projection_stays_bounded():
    import numpy as np
    from learning.visual_alignment import marker_grid, CELLS
    y, x = np.indices((30, 30))
    x, y = x.ravel(), y.ravel()
    x = np.concatenate((x, [110]))
    y = np.concatenate((y, [110]))
    rgb = np.tile([220, 30, 30], (len(x), 1))
    rgb[(x < 7)] = [30, 30, 220]
    result = marker_grid(x, y, rgb)
    assert len(result) == 2 * CELLS**2
    assert all(0 <= value <= 255 for value in result)


def test_marker_grid_rejects_degenerate_direction():
    from learning.visual_alignment import marker_grid
    coordinates = np.zeros(900)
    rgb = np.tile([220, 30, 30], (900, 1))
    rgb[:180] = [30, 30, 220]
    with np.errstate(divide="raise", invalid="raise"):
        assert marker_grid(coordinates, coordinates, rgb) == []


def test_marker_alignment_aspect_gate_is_symmetric():
    from learning.visual_alignment import aligned, SIZE
    signature = [1] * SIZE
    for a, b, expected in ((2, 2.8, True), (2, 3.2, False), (2, .5, True), (2, .3, False)):
        assert aligned(signature, signature, {"aspect": a}, {"aspect": b}) == expected
        assert aligned(signature, signature, {"aspect": b}, {"aspect": a}) == expected


def test_gradient_background_recovers_object_under_reversed_light():
    from learning.visual_perception import _gradient_background
    y, x = np.indices((128, 128))
    expected = np.zeros((128, 128), dtype=bool)
    expected[38:90, 43:85] = True
    for direction in (-1, 1):
        background = np.repeat((120 + direction * (x // 8 + y // 16)).astype(np.uint8)[:, :, None], 3, axis=2)
        assert not _gradient_background(background, 128, 128).any()
        image = background.copy()
        image[expected] += 28
        mask = _gradient_background(image, 128, 128)
        assert (mask & expected).sum() / (mask | expected).sum() > .95
