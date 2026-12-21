"""Offline regression for comparison profile expiry."""
import sys
from pathlib import Path
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from accelerated_identity import Profiles


def test_reserve_reclaims_expired_slots():
    profiles = Profiles()
    with patch("accelerated_identity.threading.Timer"), patch(
        "accelerated_identity.monotonic", return_value=100
    ):
        for index in range(8):
            profiles.reserve(("face", index))
    sample = np.ones(8)
    profiles.entries[("face", 0)] = sample
    with patch("accelerated_identity.threading.Timer"), patch(
        "accelerated_identity.monotonic", return_value=701
    ):
        profiles.reserve(("voice", 9))
    assert set(profiles.entries) == {("voice", 9)}
    assert set(profiles.deadlines) == {("voice", 9)}
    assert not sample.any()
