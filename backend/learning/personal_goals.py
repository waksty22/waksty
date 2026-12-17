"""Supervised personal learning goals backed by Chappie's existing goals tables.

Suggestions are read-only. A goal is persisted only after the supervisor
explicitly adopts it through the authenticated goals API.
"""
from __future__ import annotations

import json
import math
import sqlite3
from typing import Any

from learning.causal_learning import format_agenda_items, suggest_supervised_learning_agenda
from storage.learning_transaction import learning_transaction

MAX_GOALS = 10
MAX_EVIDENCE = 2000
MAX_USER_ID_LENGTH = 80
MAX_ASSESSMENT_DETAILS_CHARS = 32_000


def _reject_non_json_constant(value: str) -> None:
    raise ValueError(f"Constante JSON non standard : {value}")


def _unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Clé JSON dupliquée.")
        result[key] = value
    return result


def _clean_text(value: Any, field: str, limit: int) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field} doit être du texte.")
    value = value.strip()
    if not value or len(value) > limit:
        raise ValueError(f"{field} est vide ou trop long.")
    return value


def _user_id(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("Identifiant utilisateur invalide.")
    value = value.strip()
    if not value or len(value) > MAX_USER_ID_LENGTH:
        raise ValueError("Identifiant utilisateur invalide.")
    return value


def _positive_id(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value < 2**63:
        raise ValueError(f"{field} invalide.")
    return value


def _limit(value: Any, maximum: int) -> int:
    return min(_positive_id(value, "Limite"), maximum)


def _normalize(value: str) -> str:
    return " ".join(value.casefold().split())


def suggest_personal_learning_goals(
    db: sqlite3.Connection, user_id: str, limit: int = 5
) -> dict[str, Any]:
    """Derive measurable goal proposals without writing any database row."""
    user_id = _user_id(user_id)
    limit = _limit(limit, MAX_GOALS)
    # Apply the requested budget to distinct suggestions, not the first raw
    # agenda entries. The agenda has its own bounded ten-topic window.
    agenda = suggest_supervised_learning_agenda(db, user_id, limit=MAX_GOALS)
    return _proposals_from_agenda(db, user_id, agenda, limit)


def learning_context_agenda(db, user_id):
    """Reuse the same ten candidates for the five displayed items and distinct proposals."""
    owner = _user_id(user_id)
    agenda = suggest_supervised_learning_agenda(db, owner, limit=MAX_GOALS)
    return format_agenda_items(agenda["agenda"][:5]), _proposals_from_agenda(db, owner, agenda, 5)


def _proposals_from_agenda(db, user_id, agenda, limit):
    proposals: dict[str, dict[str, Any]] = {}

    for item in agenda.get("agenda", []):
        topic = str(item.get("topic") or "").strip()
        if not topic:
            continue
        kind = item.get("kind")
        if kind == "review_hypothesis":
            title = f"Clarifier une hypothèse : {topic}"[:300]
            steps = [
                "Reformuler l'hypothèse et préciser ce qui pourrait la contredire.",
                "Définir un critère observable permettant de distinguer les résultats possibles.",
                "Examiner les preuves avec le Créateur et décider si une simulation sûre est utile.",
            ]
            criterion = "Les trois étapes sont documentées avec des éléments vérifiables ; aucune hypothèse n'est déclarée vraie par défaut."
        elif kind == "observation_to_understand":
            title = f"Comprendre une observation : {topic}"[:300]
            steps = [
                "Décrire l'observation et son contexte sans ajouter d'information supposée.",
                "Lister explicitement les éléments connus et les inconnues.",
                "Décider avec le Créateur si une question vérifiable mérite d'être formulée.",
            ]
            criterion = "L'observation, ses inconnues et la décision du Créateur sont documentées."
        else:
            continue
        key = _normalize(title)
        if key in proposals:
            continue
        proposals[key] = {
            "source_kind": str(kind),
            "source_id": int(item.get("source_id", 0)),
            "topic": topic[:240],
            "title": title,
            "reason": str(item.get("reason") or "")[:500],
            "priority": item.get("priority", "low"),
            "criterion": criterion,
            "steps": steps,
            "requires_supervisor_approval": True,
            "persisted": False,
        }

    # Older active goals must remain visible after weeks of activity. Keyset
    # pagination bounds each transfer, and only candidate keys stay in memory.
    cursor = None
    while proposals:
        page = db.execute(
            "SELECT id, title FROM goals WHERE user_id=? AND status='active' "
            + ("AND id < ? " if cursor is not None else "")
            + "ORDER BY id DESC LIMIT 200",
            (user_id, cursor) if cursor is not None else (user_id,),
        ).fetchall()
        for row in page:
            if isinstance(row["title"], str):
                proposals.pop(_normalize(row["title"]), None)
        if len(page) < 200:
            break
        cursor = page[-1]["id"]

    return {
        "proposals": list(proposals.values())[:limit],
        "read_only": True,
        "goals_created": 0,
        "user_scoped": True,
        "approval_required": True,
    }


def list_personal_learning_goals(
    db: sqlite3.Connection, user_id: str, limit: int = 30
) -> dict[str, Any]:
    user_id = _user_id(user_id)
    limit = _limit(limit, 100)
    rows = db.execute(
        """SELECT id, title, status, progress, created_at, updated_at
           FROM goals WHERE user_id=? ORDER BY id DESC LIMIT ?""",
        (user_id, limit),
    ).fetchall()
    goals = [dict(row) for row in rows]
    if goals:
        by_id = {goal["id"]: goal for goal in goals}
        for goal in goals:
            goal["steps"] = []
            goal["progress"] = float(goal.get("progress") or 0.0)
        placeholders = ",".join("?" for _ in goals)
        steps = db.execute(
            f"""SELECT s.goal_id, s.id, s.description, s.status, s.evidence, s.updated_at
                FROM goal_steps s JOIN goals g ON g.id=s.goal_id
                WHERE g.user_id=? AND s.goal_id IN ({placeholders}) ORDER BY s.id""",
            (user_id, *by_id),
        ).fetchall()
        completed = set()
        for row in steps:
            step = dict(row)
            goal_id = step.pop("goal_id")
            by_id[goal_id]["steps"].append(step)
            if _completed_with_evidence(step):
                completed.add((goal_id, step["id"]))
        linked = _assessments_by_goal(db, user_id, completed)
        for goal in goals:
            goal["skill_assessments"] = linked.get(goal["id"], [])
    return {"goals": goals, "user_scoped": True, "read_only": True}


def record_personal_goal_step(
    db: sqlite3.Connection,
    user_id: str,
    goal_id: int,
    step_id: int,
    evidence: str,
    completed: bool = True,
) -> dict[str, Any]:
    """Record evidence for one step, verifying ownership through the parent goal."""
    user_id = _user_id(user_id)
    goal_id = _positive_id(goal_id, "Identifiant d’objectif")
    step_id = _positive_id(step_id, "Identifiant d’étape")
    if not isinstance(completed, bool):
        raise ValueError("completed doit être un booléen.")
    evidence = _clean_text(evidence, "Preuve", MAX_EVIDENCE)
    status = "completed" if completed else "pending"
    with learning_transaction(db):
        changed = db.execute(
            """UPDATE goal_steps SET status=?, evidence=?, updated_at=CURRENT_TIMESTAMP
               WHERE id=? AND goal_id=?
                 AND EXISTS (SELECT 1 FROM goals WHERE id=? AND user_id=?)""",
            (status, evidence, step_id, goal_id, goal_id, user_id),
        )
        if changed.rowcount != 1:
            raise ValueError("Étape introuvable pour cet utilisateur.")
        result = _refresh_goal_progress(db, user_id, goal_id)
    return {
        "goal_id": goal_id,
        "step_id": step_id,
        "step_status": status,
        "progress": result["progress"],
        "goal_status": result["status"],
        "evidence_recorded": True,
    }


def update_goal_progress(db: sqlite3.Connection, user_id: str, goal_id: int) -> dict[str, Any]:
    user_id = _user_id(user_id)
    goal_id = _positive_id(goal_id, "Identifiant d’objectif")
    with learning_transaction(db):
        return _refresh_goal_progress(db, user_id, goal_id)


def _refresh_goal_progress(db: sqlite3.Connection, user_id: str, goal_id: int) -> dict[str, Any]:
    """Both progress routes use the same evidence rules as assessment retrieval."""
    steps = db.execute(
        """SELECT s.status, s.evidence FROM goal_steps s
           JOIN goals g ON g.id=s.goal_id WHERE g.user_id=? AND s.goal_id=?""",
        (user_id, goal_id),
    ).fetchall()
    done = sum(_completed_with_evidence(step) for step in steps)
    progress = 100.0 * done / len(steps) if steps else 0.0
    status = "completed" if steps and done == len(steps) else "active"
    changed = db.execute(
        """UPDATE goals SET progress=?, status=?, updated_at=CURRENT_TIMESTAMP
           WHERE id=? AND user_id=?""",
        (progress, status, goal_id, user_id),
    )
    if changed.rowcount != 1:
        raise ValueError("Objectif introuvable ou non modifiable pour cet utilisateur.")
    return {"goal_id": goal_id, "progress": progress, "status": status}


def list_goal_skill_assessments(
    db: sqlite3.Connection, user_id: str, goal_id: int
) -> list[dict[str, Any]]:
    """Return only supervisor-approved assessment records explicitly linked to this user's goal."""
    user_id = _user_id(user_id)
    goal_id = _positive_id(goal_id, "Identifiant d’objectif")
    owner = db.execute(
        "SELECT id FROM goals WHERE id=? AND user_id=?",
        (goal_id, user_id),
    ).fetchone()
    if owner is None:
        raise ValueError("Objectif introuvable pour cet utilisateur.")
    steps = db.execute(
        """SELECT s.id, s.status, s.evidence FROM goal_steps s
           JOIN goals g ON g.id=s.goal_id WHERE g.user_id=? AND s.goal_id=?""",
        (user_id, goal_id),
    ).fetchall()
    completed = {(goal_id, row["id"]) for row in steps if _completed_with_evidence(row)}
    return _assessments_by_goal(db, user_id, completed).get(goal_id, [])


def _completed_with_evidence(step: Any) -> bool:
    return (
        step["status"] == "completed" and isinstance(step["evidence"], str)
        and bool(step["evidence"].strip())
    )


def _assessment_rows(db: sqlite3.Connection, user_id: str):
    """Scan once in absolute date order, including ties across page boundaries."""
    before = None
    while True:
        bound = " AND (julianday(tested_at), id) < (?, ?)" if before else ""
        rows = db.execute(
            """SELECT id, test_name, passed, score, tested_at, details, julianday(tested_at) AS instant
               FROM competency_tests
               WHERE user_id=? AND passed=1 AND score BETWEEN 70 AND 100
                 AND typeof(tested_at)='text' AND julianday(tested_at) IS NOT NULL
                 AND typeof(details)='text' AND length(details) BETWEEN 1 AND ?"""
            + bound + " ORDER BY julianday(tested_at) DESC, id DESC LIMIT 256",
            (user_id, MAX_ASSESSMENT_DETAILS_CHARS, *(before or ())),
        ).fetchall()
        yield from rows
        if len(rows) < 256:
            return
        before = (rows[-1]["instant"], rows[-1]["id"])


def _assessments_by_goal(
    db: sqlite3.Connection, user_id: str, completed: set[tuple[int, int]]
) -> dict[int, list[dict[str, Any]]]:
    """Apply the 100-result bound per goal after verifying the linked evidence."""
    if not completed:
        return {}
    exists = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='competency_tests'"
    ).fetchone()
    if exists is None:
        return {}
    remaining = {goal_id for goal_id, _ in completed}
    linked = {goal_id: [] for goal_id in remaining}
    for row in _assessment_rows(db, user_id):
        raw_details = row["details"]
        if (
            not isinstance(raw_details, str)
            or not raw_details
            or len(raw_details) > MAX_ASSESSMENT_DETAILS_CHARS
        ):
            continue
        try:
            details = json.loads(
                raw_details,
                parse_constant=_reject_non_json_constant, object_pairs_hook=_unique_fields,
            )
            if not isinstance(details, dict):
                continue
            # Validate nested values as strict JSON as well, including
            # already-decoded non-finite constants and excessive nesting.
            json.dumps(details, ensure_ascii=False, allow_nan=False).encode("utf-8")
        except (TypeError, ValueError, OverflowError, RecursionError):
            continue
        linked_goal_id = details.get("goal_id")
        if (
            isinstance(linked_goal_id, bool)
            or not isinstance(linked_goal_id, int)
            or linked_goal_id not in remaining
        ):
            continue
        if details.get("source") != "supervised_assessment" or details.get("supervisor_approved") is not True:
            continue
        test_name = row["test_name"]
        passed = row["passed"]
        raw_score = row["score"]
        if not isinstance(test_name, str) or not test_name.strip():
            continue
        if isinstance(passed, bool) or not isinstance(passed, int) or passed != 1:
            continue
        if isinstance(raw_score, bool) or not isinstance(raw_score, (int, float)):
            continue
        try:
            score = float(raw_score)
        except (OverflowError, TypeError, ValueError):
            continue
        if not math.isfinite(score) or not 70 <= score <= 100:
            continue
        raw_evidence = details.get("evidence")
        if not isinstance(raw_evidence, str) or not raw_evidence.strip():
            continue
        goal_step_id = details.get("goal_step_id")
        if (
            isinstance(goal_step_id, bool)
            or not isinstance(goal_step_id, int)
            or goal_step_id < 1
        ):
            continue
        if (linked_goal_id, goal_step_id) not in completed:
            continue
        tested_at = row["tested_at"]
        if not isinstance(tested_at, str) or not tested_at.strip():
            continue
        linked[linked_goal_id].append({
            "test_name": test_name.strip(),
            "passed": True,
            "score": score,
            "tested_at": tested_at,
            "goal_step_id": goal_step_id,
            "evidence": raw_evidence.strip()[:500],
        })
        if len(linked[linked_goal_id]) == 100:
            remaining.remove(linked_goal_id)
            if not remaining:
                break
    return linked


def compare_learning_priorities(db, user_id: str, goal_ids: list[int]) -> dict[str, Any]:
    """Compare adopted goals without accepting a plan or applying any change.

    A documented preference refers to an exact goal title in the reserved
    learning_goal domain. Never infer a priority from arbitrary profile text.
    """
    from cognition.development import valid_preference

    owner = _user_id(user_id)
    if not isinstance(goal_ids, list) or not 2 <= len(goal_ids) <= MAX_GOALS:
        raise ValueError("Comparez entre deux et dix objectifs.")
    ids = {_positive_id(value, "Objectif") for value in goal_ids}
    if len(ids) != len(goal_ids):
        raise ValueError("Chaque objectif doit être distinct.")
    slots = ",".join("?" for _ in ids)
    # Steps and preferences must belong to the same snapshot. A detail
    # overflow must never silently discard a contradictory preference.
    rows = db.execute(
        f"""WITH chosen AS (
               SELECT id, title, user_id FROM goals
               WHERE user_id=? AND status='active' AND id IN ({slots})
           )
           SELECT g.id AS goal_id,g.title,'step' AS kind,s.id,s.status,s.evidence,
                  NULL AS domain,NULL AS preference,NULL AS basis,NULL AS confidence
           FROM chosen g LEFT JOIN goal_steps s ON s.goal_id=g.id
           UNION ALL
           SELECT g.id,g.title,'preference',p.id,NULL,p.evidence,
                  p.domain,p.preference,p.basis,p.confidence
           FROM chosen g JOIN preference_evidence p
             ON p.user_id=g.user_id AND p.domain='learning_goal' AND p.preference=g.title
           LIMIT 501""", (owner, *sorted(ids)),
    ).fetchall()
    if len(rows) > 500:
        raise ValueError("Trop de preuves pour une comparaison complète.")
    grouped = {}
    for row in rows:
        goal = grouped.setdefault(row["goal_id"], {
            "id": row["goal_id"], "title": _clean_text(row["title"], "Titre", 300),
            "completed_step_ids": [], "pending_step_ids": [], "preference_ids": [],
        })
        if row["kind"] == "preference":
            if valid_preference(dict(row)) and row["confidence"] > 0:
                goal["preference_ids"].append(row["id"])
        elif row["id"] is not None:
            if _completed_with_evidence(row):
                goal["completed_step_ids"].append(row["id"])
            elif row["status"] == "pending":
                goal["pending_step_ids"].append(row["id"])
            else:
                raise ValueError("État ou preuve d’étape incohérent.")
    if ids != grouped.keys() or any(not g["pending_step_ids"] for g in grouped.values()):
        raise ValueError("Chaque objectif doit être actif et avoir une étape en attente.")
    goals = [grouped[key] for key in sorted(ids)]
    for goal in goals:
        for field in ("completed_step_ids", "pending_step_ids", "preference_ids"):
            goal[field].sort()
    preferred = [g for g in goals if g["preference_ids"]]
    started = [g for g in goals if g["completed_step_ids"]]
    candidates = preferred or started
    selected = candidates[0]["id"] if len(candidates) == 1 else None
    if preferred:
        reason = "documented_preference" if selected else "conflicting_preferences"
    else:
        reason = "resume_evidenced_work" if selected else "supervisor_choice_needed"
    return {"recommended_goal_id": selected, "reason": reason, "goals": goals,
            "read_only": True, "requires_supervisor_approval": True}
