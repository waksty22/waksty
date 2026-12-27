"""Nonpersonal tests of the common supervised feature extractor."""

import pytest
from learning.volunteer_features import descriptor

np = pytest.importorskip("numpy")


def test_speaker_requires_speech_like_signal():
    for raw in (
        bytes(64000),
        (np.sin(np.arange(32000) * 0.12) * 5000).astype("<i2").tobytes(),
        np.random.default_rng(42).integers(-3000, 3000, 32000, dtype="<i2").tobytes(),
    ):
        with pytest.raises(ValueError):
            descriptor("voice", raw)


def test_roll_and_exposure_on_drawn_faces_only():
    """No volunteers or stored media. The angle is estimated before comparison."""
    import cv2
    from learning.volunteer_features import resemblance

    def drawing(angle, shift, eye_shift, light):
        canvas = np.full((240, 240), 220, np.uint8)

        def ellipse(x, y, rx, ry, value):
            cv2.ellipse(canvas, (x + shift, y), (rx, ry), 0, 0, 360, value, -1)

        ellipse(120, 116, 76, 99, 66)
        ellipse(120, 126, 69, 88, 175)
        for x in (91, 149):
            ellipse(x, 94 + eye_shift, 18, 4, 50)
            ellipse(x, 107 + eye_shift, 16, 8, 232)
            ellipse(x, 107 + eye_shift, 7, 8, 25)
            ellipse(x - 2, 105 + eye_shift, 2, 2, 235)
        ellipse(120, 134, 9, 13, 142)
        ellipse(120, 148, 10, 3, 99)
        cv2.ellipse(canvas, (120 + shift, 159), (29, 17), 0, 10, 170, 60, 4)
        matrix = cv2.getRotationMatrix2D((120, 120), angle, 1)
        frame = cv2.warpAffine(
            cv2.GaussianBlur(canvas, (5, 5), 1), matrix, (240, 240), borderValue=220
        )
        return descriptor(
            "face", np.clip(frame * light + 7, 0, 255).astype(np.uint8).tobytes()
        )

    refs = [drawing(0, dx, 0, 1.0) for dx in (-2, 0, 2)]
    for angle in (-14, -8, 0, 8, 14):
        assert resemblance("face", refs, drawing(angle, 1, 0, 0.81)) == "similar"
        assert resemblance("face", refs, drawing(angle, 1, 14, 0.81)) != "similar"
    with pytest.raises(ValueError):
        descriptor("face", bytes(240 * 240))
