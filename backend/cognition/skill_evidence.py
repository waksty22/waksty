"""Build cognitive skill levels only from distinct, supervised branch assessments."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from cognition.catalog import COGNITIVE_CATALOG

MIN_EVIDENCE_LENGTH = 20
MAX_EVIDENCE_LENGTH = 2000
MAX_ASSESSMENT_DETAILS_CHARS = 32_000


def _timestamp_instant(value: str) -> datetime | None:
    """Parse a stored ISO timestamp as an absolute UTC instant."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return None


def normalize_evidence_text(value: str) -> str:
    """Normalize evidence for duplicate detection without changing its stored text."""
    return " ".join(value.split()).casefold()


def _reject_non_json_constant(value: str) -> None:
    raise ValueError(f"Constante JSON non standard : {value}")


def _unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("Duplicate assessment field.")
        obj[key] = value
    return obj


def decode_assessment_details(value: Any) -> dict[str, Any] | None:
    """Reject ambiguous evidence before JSON decoding can discard duplicate keys."""
    try:
        if isinstance(value, str):
            if len(value) > MAX_ASSESSMENT_DETAILS_CHARS:
                return None
            value = json.loads(value, parse_constant=_reject_non_json_constant,
                               object_pairs_hook=_unique_fields)
        if not isinstance(value, dict):
            return None
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        if len(encoded) > MAX_ASSESSMENT_DETAILS_CHARS:
            return None
        encoded.encode("utf-8")
    except (TypeError, ValueError, OverflowError, RecursionError):
        return None
    return value


def assessment_status(details: Any, passed: Any, score: Any) -> str:
    """One evidence threshold for recall, Chat/Live context and skill progression."""
    if (not isinstance(details, dict) or details.get("source") != "supervised_assessment"
            or details.get("supervisor_approved") is not True):
        return "assessment_provenance_unconfirmed"
    evidence = details.get("evidence")
    if (
        type(passed) is int and passed == 1
        and type(score) in (float, int) and 70 <= score <= 100
        and isinstance(evidence, str)
        and MIN_EVIDENCE_LENGTH <= len(evidence.strip()) <= MAX_EVIDENCE_LENGTH
    ):
        return "supervised_skill_validated"
    return "supervised_assessment_not_validated"


def build_validated_skill_data(
    rows: list[dict[str, Any]],
    catalog: dict[str, dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], int]:
    """Return engine-shaped branch data and the number of unique passing proofs.

    A row must contain an exact branch key, a finite numeric passing score,
    explicit supervisor approval, the supervised-assessment source, and
    meaningful textual evidence. Invalid/coerced values are ignored.
    """
    source_catalog = COGNITIVE_CATALOG if catalog is None else catalog
    grouped: dict[tuple[str, str], dict[str, dict[str, Any]]] = {}
    if not isinstance(rows, list) or not isinstance(source_catalog, dict):
        return {}, 0

    for row in rows:
        if not isinstance(row, dict):
            continue
        test_name = row.get("test_name")
        if not isinstance(test_name, str) or test_name.count(":") != 1:
            continue
        system_key, branch_key = (part.strip() for part in test_name.split(":", 1))
        if not system_key or not branch_key or system_key not in source_catalog:
            continue
        system_info = source_catalog[system_key]
        if not isinstance(system_info, dict):
            continue

        details = decode_assessment_details(row.get("details"))
        if assessment_status(details, row.get("passed"), row.get("score")) != "supervised_skill_validated":
            continue
        score = float(row["score"])

        branches = system_info.get("sub_branches", {})
        if not isinstance(branches, dict) or branch_key not in branches:
            continue
        branch_info = branches[branch_key]
        if not isinstance(branch_info, dict):
            continue

        evidence_key = normalize_evidence_text(details["evidence"])
        tested_at = row.get("tested_at", "")
        if not isinstance(tested_at, str):
            continue
        # Keep the earliest dated result for an exact proof, regardless
        # of input order. If legacy rows have no timestamp, prefer a dated
        # result; if both are undated, retain the first encountered result.
        # Re-submitting identical evidence with a higher score must not
        # silently upgrade the skill; independent evidence is required.
        evidence_map = grouped.setdefault((system_key, branch_key), {})
        existing = evidence_map.get(evidence_key)
        candidate = {"score": score, "tested_at": tested_at}
        if existing is None:
            evidence_map[evidence_key] = candidate
        else:
            existing_instant = _timestamp_instant(existing["tested_at"])
            candidate_instant = _timestamp_instant(tested_at)
            if candidate_instant is not None and (
                existing_instant is None or candidate_instant < existing_instant
            ):
                evidence_map[evidence_key] = candidate

    engine_data: dict[str, Any] = {}
    total = 0
    for (system_key, branch_key), evidence_map in grouped.items():
        assessments = list(evidence_map.values())
        scores = [item["score"] for item in assessments]
        average_score = sum(scores) / len(scores)
        confidence = min(1.0, len(assessments) / 3.0)
        # One supervised success is an initial signal, not mastery.
        engine_data.setdefault(system_key, {})[branch_key] = {
            "level": int(round(average_score * 0.30 * confidence)),
            "mastery": average_score,
            "confidence": confidence,
            "xp": len(assessments) * 10,
            "evidence": "Évaluations supervisées distinctes : " + str(len(assessments)),
        }
        total += len(assessments)
    return engine_data, total
