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
