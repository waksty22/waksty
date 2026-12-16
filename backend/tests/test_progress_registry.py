import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.chappie_progress import REGISTRY, TRACKER, render


def test_published_tables_match_both_rubrics():
    data = json.loads(REGISTRY.read_text(encoding="utf-8"))
    assert render(data) in TRACKER.read_text(encoding="utf-8")


@pytest.mark.parametrize("damage", ["duplicate", "missing", "no_test", "no_commit", "official"])
def test_invalid_or_unproven_score_cannot_be_published(damage):
    data = json.loads(REGISTRY.read_text(encoding="utf-8"))
    if damage == "duplicate":
        data["objectives"][1]["id"] = "A1"
    if damage == "missing":
        data["objectives"].pop()
    if damage == "no_test":
        data["objectives"][0]["tests"] = []
    if damage == "no_commit":
        data["objectives"][0]["validated_commit"] = None
    if damage == "official":
        data["official"]["rows"][0]["total"] += 1
    with pytest.raises(ValueError):
        render(data)
