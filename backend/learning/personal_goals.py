"""Supervised personal learning goals backed by Chappie's existing goals tables.

Suggestions are read-only. A goal is persisted only after the supervisor
explicitly adopts it through the authenticated goals API.
"""
from __future__ import annotations

import json
import math
import sqlite3
import uuid
from typing import Any

from learning.causal_learning import suggest_supervised_learning_agenda

MAX_GOALS = 10
MAX_EVIDENCE = 2000
MAX_USER_ID_LENGTH = 80
MAX_ASSESSMENT_DETAILS_CHARS = 32_000


def _reject_non_json_constant(value: str) -> None:
    raise ValueError(f"Constante JSON non standard : {value}")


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
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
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
    agenda = suggest_supervised_learning_agenda(db, user_id, limit=limit)
    existing = db.execute(
        "SELECT title FROM goals WHERE user_id=? AND status='active' ORDER BY id DESC LIMIT 100",
        (user_id,),
    ).fetchall()
    active_titles = {_normalize(str(row["title"])) for row in existing}
    proposals: list[dict[str, Any]] = []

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
        if _normalize(title) in active_titles:
            continue
        proposals.append({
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
        })

    return {
        "proposals": proposals[:limit],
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
    goals: list[dict[str, Any]] = []
    for row in rows:
        goal = dict(row)
        steps = db.execute(
            """SELECT id, description, status, evidence, updated_at
               FROM goal_steps WHERE goal_id=? ORDER BY id ASC""",
            (goal["id"],),
        ).fetchall()
        goal["steps"] = [dict(step) for step in steps]
        goal["progress"] = float(goal.get("progress") or 0.0)
        goal["skill_assessments"] = list_goal_skill_assessments(
            db, user_id, int(goal["id"])
        )
        goals.append(goal)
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
    row = db.execute(
        """SELECT s.id, s.goal_id FROM goal_steps s
           JOIN goals g ON g.id=s.goal_id
           WHERE s.id=? AND s.goal_id=? AND g.user_id=?""",
        (step_id, goal_id, user_id),
    ).fetchone()
    if row is None:
        raise ValueError("Étape introuvable pour cet utilisateur.")
    status = "completed" if completed else "pending"
    savepoint = f"personal_goal_step_{uuid.uuid4().hex}"
    db.execute(f"SAVEPOINT {savepoint}")
    try:
        db.execute(
            """UPDATE goal_steps SET status=?, evidence=?, updated_at=CURRENT_TIMESTAMP
               WHERE id=? AND goal_id=?""",
            (status, evidence, step_id, goal_id),
        )
        stats = db.execute(
            """SELECT COUNT(*) AS total,
                      SUM(CASE WHEN status='completed' AND length(trim(evidence))>0
                               THEN 1 ELSE 0 END) AS done
               FROM goal_steps WHERE goal_id=?""",
            (goal_id,),
        ).fetchone()
        total = int(stats["total"] or 0)
        done = int(stats["done"] or 0)
        progress = 100.0 * done / total if total else 0.0
        goal_status = "completed" if total > 0 and done == total else "active"
        db.execute(
            """UPDATE goals SET progress=?, status=?, updated_at=CURRENT_TIMESTAMP
               WHERE id=? AND user_id=?""",
            (progress, goal_status, goal_id, user_id),
        )
        db.execute(f"RELEASE SAVEPOINT {savepoint}")
    except Exception:
        db.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
        db.execute(f"RELEASE SAVEPOINT {savepoint}")
        raise
    db.commit()
    return {
        "goal_id": goal_id,
        "step_id": step_id,
        "step_status": status,
        "progress": progress,
        "goal_status": goal_status,
        "evidence_recorded": True,
    }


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
    exists = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='competency_tests'"
    ).fetchone()
    if exists is None:
        return []
    rows = db.execute(
        """SELECT test_name, passed, score, tested_at, details
           FROM competency_tests WHERE user_id=? ORDER BY COALESCE(julianday(tested_at), -1.0) DESC, id DESC LIMIT 100""",
        (user_id,),
    ).fetchall()
    linked: list[dict[str, Any]] = []
    for row in rows:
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
                parse_constant=_reject_non_json_constant,
            )
            if not isinstance(details, dict):
                continue
            # Validate nested values as strict JSON as well, including
            # already-decoded non-finite constants and excessive nesting.
            json.dumps(details, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError, OverflowError, RecursionError):
            continue
        linked_goal_id = details.get("goal_id")
        if (
            isinstance(linked_goal_id, bool)
            or not isinstance(linked_goal_id, int)
            or linked_goal_id != goal_id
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
        step = db.execute(
            """SELECT 1 FROM goal_steps
               WHERE id=? AND goal_id=? AND status='completed'
                 AND length(trim(evidence))>0""",
            (goal_step_id, goal_id),
        ).fetchone()
        if step is None:
            continue
        tested_at = row["tested_at"]
        if not isinstance(tested_at, str) or not tested_at.strip():
            continue
        linked.append({
            "test_name": test_name.strip(),
            "passed": True,
            "score": score,
            "tested_at": tested_at,
            "goal_step_id": goal_step_id,
            "evidence": raw_evidence.strip()[:500],
        })
    return linked
