"""Chappie V26 — affect, raisonnement décisionnel et personnalité émergente.

Les émotions sont des états logiciels simulés, jamais présentés comme des
sensations humaines. Les préférences ne sont enregistrées que sur déclaration
explicite ou choix documenté ; aucune préférence n'est inférée d'une réponse LLM.
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timedelta, timezone
from typing import Any


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _text(value: Any, limit: int = 2000) -> str:
    if value is None:
        return ""
    return str(value).strip()[:limit]


def _confidence(value: Any, default: float = 0.5) -> float:
    try:
        number = float(value)
        if not math.isfinite(number):
            return default
        return max(0.0, min(1.0, number))
    except (TypeError, ValueError, OverflowError):
        return default


def _json(value: Any) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return "{}"


def init_development_tables(db) -> None:
    db.executescript("""
        CREATE TABLE IF NOT EXISTS affective_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            source TEXT NOT NULL,
            event_label TEXT NOT NULL,
            state_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_affective_user_time
            ON affective_history(user_id, id DESC);

        CREATE TABLE IF NOT EXISTS decision_journal (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            question TEXT NOT NULL,
            options_json TEXT NOT NULL,
            chosen_option TEXT NOT NULL DEFAULT '',
            reasons TEXT NOT NULL DEFAULT '',
            evidence_json TEXT NOT NULL DEFAULT '[]',
            confidence REAL NOT NULL DEFAULT 0.5,
            outcome TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'considered'
                CHECK(status IN ('considered','chosen','evaluated','revised')),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_decisions_user_time
            ON decision_journal(user_id, id DESC);

        CREATE TABLE IF NOT EXISTS preference_evidence (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            domain TEXT NOT NULL,
            preference TEXT NOT NULL,
            evidence TEXT NOT NULL,
            basis TEXT NOT NULL CHECK(basis IN ('explicit_statement','documented_choice')),
            confidence REAL NOT NULL DEFAULT 0.7,
            created_at TEXT NOT NULL,
            UNIQUE(user_id, domain, preference, evidence)
        );
        CREATE INDEX IF NOT EXISTS idx_preferences_user_domain
            ON preference_evidence(user_id, domain, id DESC);
    """)


_AFFECT_FIELDS = frozenset({"joy", "fear", "curiosity", "frustration", "sadness", "energy"})


def _valid_affect(state: Any) -> bool:
    return (
        isinstance(state, dict) and bool(state) and state.keys() <= _AFFECT_FIELDS
        and all(type(value) in (int, float) and 0 <= value <= 100 for value in state.values())
    )


def decode_affective_state(raw: Any) -> dict[str, Any] | None:
    """Preserve partial legacy observations without inventing missing measurements."""
    if not isinstance(raw, str) or len(raw) > 4096:
        return None

    def unique_fields(pairs):
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError("Mesure affective ambiguë")
        return fields

    try:
        state = json.loads(raw, object_pairs_hook=unique_fields)
    except (ValueError, RecursionError):
        return None
    return state if _valid_affect(state) else None


def _evidence_text(value: Any, limit: int) -> bool:
    if not isinstance(value, str) or not value.strip() or len(value) > limit or "\x00" in value:
        return False
    try:
        value.encode("utf-8")
    except UnicodeError:
        return False
    return True


def record_affective_snapshot(
    db, user_id: str, emotions: dict[str, Any],
    source: str = "conversation", event_label: str = "interaction",
) -> dict[str, Any]:
    if not _evidence_text(user_id, 256) or not isinstance(emotions, dict):
        raise ValueError("Utilisateur ou état affectif invalide.")
    if emotions.get("user_id", user_id) != user_id:
        raise ValueError("L'état affectif appartient à un autre utilisateur.")
    if not _evidence_text(source, 40) or not _evidence_text(event_label, 120):
        raise ValueError("Source ou événement affectif invalide.")
    observed = {key: value for key, value in emotions.items() if key in _AFFECT_FIELDS}
    if not _valid_affect(observed):
        raise ValueError("Mesures affectives invalides.")
    state = {key: round(value, 2) for key, value in observed.items()}
    now = _now()
    cursor = db.execute(
        """INSERT INTO affective_history
        (user_id, source, event_label, state_json, created_at)
        VALUES (?, ?, ?, ?, ?)""",
        (user_id, source.strip(), event_label.strip(), _json(state), now),
    )
    return {"id": cursor.lastrowid, "state": state, "created_at": now}


def list_affective_history(db, user_id: str, limit: int = 30) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit), 100))
    rows = db.execute(
        """SELECT id, source, event_label, state_json, created_at
        FROM affective_history WHERE user_id=? ORDER BY id DESC LIMIT ?""",
        (user_id, limit),
    ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["state"] = decode_affective_state(item.pop("state_json"))
        item["state_valid"] = item["state"] is not None
        result.append(item)
    return result


def record_decision(
    db, user_id: str, question: str, options: list[Any],
    chosen_option: str = "", reasons: str = "",
    evidence: list[Any] | None = None, confidence: Any = 0.5,
) -> dict[str, Any]:
    def text(value: Any, limit: int, *, required: bool = True) -> str:
        if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
            raise ValueError("Texte de décision invalide ou trop long.")
        value.encode("utf-8")
        return value.strip()

    question = text(question, 2000)
    if not isinstance(options, list) or not 1 <= len(options) <= 12:
        raise ValueError("La décision doit proposer entre 1 et 12 options.")
    clean_options = [text(option, 500) for option in options]
    if len(set(clean_options)) != len(clean_options):
        raise ValueError("Les options doivent être distinctes.")
    chosen = text(chosen_option, 500, required=False)
    reasons = text(reasons, 2000, required=False)
    if type(confidence) not in (int, float) or not 0 <= confidence <= 1:
        raise ValueError("La confiance doit être un nombre entre 0 et 1.")
    if evidence is not None and not isinstance(evidence, list):
        raise ValueError("Les preuves doivent être fournies dans une liste.")
    try:
        evidence_json = json.dumps(evidence or [], ensure_ascii=False, allow_nan=False)
        evidence_json.encode("utf-8")
    except (ValueError, TypeError, RecursionError, OverflowError) as exc:
        raise ValueError("Preuve de décision JSON invalide.") from exc
    if chosen and chosen not in clean_options:
        raise ValueError("L'option choisie doit figurer parmi les options proposées.")
    now = _now()
    status = "chosen" if chosen else "considered"
    cursor = db.execute(
        """INSERT INTO decision_journal
        (user_id, question, options_json, chosen_option, reasons,
         evidence_json, confidence, status, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (user_id, question, _json(clean_options), chosen, reasons,
         evidence_json, confidence, status, now, now),
    )
    return {
        "id": cursor.lastrowid, "question": question, "options": clean_options,
        "chosen_option": chosen, "reasons": reasons,
        "confidence": confidence, "status": status,
        "created_at": now,
    }


def evaluate_decision(
    db, user_id: str, decision_id: int, outcome: str,
    revised_choice: str = "",
) -> dict[str, Any]:
    if type(decision_id) is not int or not 1 <= decision_id < 2**63:
        raise ValueError("Identifiant de décision invalide.")
    if not isinstance(outcome, str) or not isinstance(revised_choice, str):
        raise ValueError("Le résultat et le choix révisé doivent être du texte.")
    row = db.execute(
        "SELECT * FROM decision_journal WHERE id=? AND user_id=?",
        (int(decision_id), user_id),
    ).fetchone()
    if row is None:
        raise ValueError("Décision introuvable.")
    if row["status"] in {"evaluated", "revised"}:
        raise ValueError(
            "Cette décision possède déjà un résultat évalué ; "
            "le résultat initial ne peut pas être écrasé."
        )
    if len(outcome) > 3000 or len(revised_choice) > 500:
        raise ValueError("Résultat ou choix révisé trop long.")
    outcome = outcome.strip()
    if not outcome:
        raise ValueError("Le résultat observé est obligatoire.")
    revised_choice = revised_choice.strip()
    choice = revised_choice or row["chosen_option"]
    try:
        options = json.loads(row["options_json"])
    except (ValueError, TypeError, RecursionError):
        options = None
    if not isinstance(options, list) or not options or not all(
        isinstance(option, str) and option.strip() for option in options
    ):
        raise ValueError("Options de décision invalides.")
    if choice and choice not in options:
        raise ValueError("Le choix révisé doit figurer parmi les options.")
    status = "revised" if revised_choice and revised_choice != row["chosen_option"] else "evaluated"
    now = _now()
    cursor = db.execute(
        """UPDATE decision_journal SET outcome=?, chosen_option=?,
        status=?, updated_at=? WHERE id=? AND user_id=?
        AND status IN ('considered', 'chosen')""",
        (outcome, choice, status, now, int(decision_id), user_id),
    )
    if cursor.rowcount != 1:
        raise ValueError(
            "Cette décision a déjà été évaluée par une autre opération ; "
            "son résultat ne peut pas être remplacé."
        )
    return {"id": int(decision_id), "outcome": outcome,
            "chosen_option": choice, "status": status, "updated_at": now}


def list_decisions(db, user_id: str, limit: int = 30) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit), 100))
    rows = db.execute(
        """SELECT * FROM decision_journal WHERE user_id=?
        ORDER BY id DESC LIMIT ?""", (user_id, limit)
    ).fetchall()
    return [decision_view(row) for row in rows]


def decision_view(row: Any) -> dict[str, Any]:
    """Decode decision records identically in the journal and Chat/Live."""
    def unique_keys(pairs):
        value = dict(pairs)
        if len(pairs) != len(value):
            raise ValueError("Clé JSON ambiguë.")
        return value

    item = dict(row)
    for field in ("options", "evidence"):
        raw = item.pop(field + "_json", None)
        try:
            parsed = json.loads(raw, object_pairs_hook=unique_keys)
            if not isinstance(parsed, list):
                raise ValueError("Liste attendue.")
            if field == "options" and not all(isinstance(v, str) and v.strip() for v in parsed):
                raise ValueError("Option invalide.")
            json.dumps(parsed, allow_nan=False, ensure_ascii=False).encode("utf-8")
        except (ValueError, TypeError, RecursionError, OverflowError):
            parsed = None
        item[field] = parsed
        item[field + "_valid"] = parsed is not None
    if "confidence" in item:
        confidence = item["confidence"]
        if type(confidence) not in (int, float) or not 0 <= confidence <= 1:
            item["confidence"] = None
    return item


    return result


def valid_preference(item: dict[str, Any]) -> bool:
    confidence = item.get("confidence")
    return (
        _evidence_text(item.get("domain"), 100)
        and _evidence_text(item.get("preference"), 500)
        and _evidence_text(item.get("evidence"), 2000)
        and item.get("basis") in ("explicit_statement", "documented_choice")
        and type(confidence) in (float, int) and 0 <= confidence <= 1
    )


def record_preference(
    db, user_id: str, domain: str, preference: str,
    evidence: str, basis: str = "explicit_statement",
    confidence: Any = 0.8,
) -> dict[str, Any]:
    if not _evidence_text(user_id, 256) or not valid_preference({
        "domain": domain, "preference": preference, "evidence": evidence,
        "basis": basis, "confidence": confidence,
    }):
        raise ValueError("Domaine, préférence, preuve, provenance ou confiance invalide.")
    domain, preference, evidence = domain.strip(), preference.strip(), evidence.strip()
    now = _now()
    db.execute(
        """INSERT OR IGNORE INTO preference_evidence
        (user_id, domain, preference, evidence, basis, confidence, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (user_id, domain, preference, evidence, basis, confidence, now),
    )
    row = db.execute(
        """SELECT id, domain, preference, evidence, basis, confidence, created_at
        FROM preference_evidence
        WHERE user_id=? AND domain=? AND preference=? AND evidence=?""",
        (user_id, domain, preference, evidence),
    ).fetchone()
    if row is None or row["basis"] != basis or row["confidence"] != confidence:
        raise ValueError("Cette preuve possède déjà une provenance ou une confiance différente.")
    return dict(row)


def list_preferences(db, user_id: str, limit: int = 50) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit), 100))
    result = []
    offset = 0
    page_size = limit
    while len(result) < limit:
        # Keep the normal read to one bounded request. Only page past invalid rows.
        rows = db.execute(
            """SELECT id, domain, preference, evidence, basis, confidence, created_at
            FROM preference_evidence WHERE user_id=?
            ORDER BY domain ASC, id DESC LIMIT ? OFFSET ?""",
            (user_id, page_size, offset),
        ).fetchall()
        for row in rows:
            item = dict(row)
            if valid_preference(item):
                result.append(item)
                if len(result) == limit:
                    return result
        if len(rows) < page_size:
            break
        offset += len(rows)
        page_size = 100
    return result


def development_statistics(db, user_id: str) -> dict[str, int]:
    def count(table: str) -> int:
        return int(db.execute(
            f"SELECT COUNT(*) FROM {table} WHERE user_id=?", (user_id,)
        ).fetchone()[0])
    return {
        "affective_snapshots": count("affective_history"),
        "decisions": count("decision_journal"),
        "documented_preferences": count("preference_evidence"),
    }


def simulated_disposition(history: list[dict[str, Any]]) -> dict[str, Any]:
    """Describe recent behavior from newest-first evidence, never fill missing values."""
    samples = []
    seen = set()
    for event in history:
        state = event.get("state")
        identifier = event.get("id")
        if (type(identifier) is not int or identifier <= 0 or identifier in seen
                or not _valid_affect(state) or not {"curiosity", "fear"} <= state.keys()
                or not _evidence_text(event.get("source"), 40)
                or not _evidence_text(event.get("event_label"), 120)):
            continue
        seen.add(identifier)
        samples.append((identifier, state["curiosity"] - state["fear"]))
        if len(samples) == 12:
            break

    profile = {
        "simulated": True, "permanent_trait": False,
        "evidence_ids": [identifier for identifier, _ in samples],
        "tendency": "undetermined", "initiative": "wait",
    }
    # One event cannot establish a recurring pattern. Require two thirds of
    # the recent paired measures to point in the same direction.
    if len(samples) >= 3:
        if sum(delta > 0 for _, delta in samples) * 3 >= 2 * len(samples):
            profile.update(tendency="curious", initiative="offer_one_question")
        elif sum(delta < 0 for _, delta in samples) * 3 >= 2 * len(samples):
            profile.update(tendency="cautious", initiative="ask_before_exploring")
        else:
            profile["tendency"] = "mixed"
    return profile



# The time scale is deliberately separate from the last twelve observations.
# Each UTC day has one vote so an intensive session cannot establish a lasting
# pattern. The rolling period lets a pattern change or expire without writes.
LONGITUDINAL_WINDOW_DAYS = 28
LONGITUDINAL_MIN_DAYS = 6
LONGITUDINAL_MIN_SPAN_DAYS = 14
LONGITUDINAL_MAX_IDLE_DAYS = 7
LONGITUDINAL_DAILY_LIMIT = 12


def _majority(votes: list[str]) -> str:
    if not votes:
        return "undetermined"
    for direction in ("curious", "cautious"):
        if votes.count(direction) * 3 >= 2 * len(votes):
            return direction
    return "mixed"


def longitudinal_disposition(db, user_id: str, *, now: datetime | None = None) -> dict[str, Any]:
    """Infer a reversible, dated software tendency on demand, not a human trait.

    At most twelve newest rows per UTC day are returned in one query. A day
    with incomplete, invalid or ambiguous evidence cannot be manufactured
    from missing fields. This is not a hot-path chat or Live query.
    """
    now = datetime.now(timezone.utc) if now is None else now
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("La date de référence doit être horodatée.")
    now = now.astimezone(timezone.utc)
    today = now.date()
    start = today - timedelta(days=LONGITUDINAL_WINDOW_DAYS - 1)
    rows = db.execute(
        """WITH daily_samples AS (
            SELECT id, source, event_label, state_json, created_at,
                ROW_NUMBER() OVER (PARTITION BY substr(created_at, 1, 10)
                    ORDER BY id DESC) AS sample_rank
            FROM affective_history
            WHERE user_id=? AND substr(created_at, 1, 10) BETWEEN ? AND ?
        ) SELECT id, source, event_label, state_json, created_at
        FROM daily_samples WHERE sample_rank <= ?
        ORDER BY created_at ASC, id ASC""",
        (user_id, start.isoformat(), today.isoformat(), LONGITUDINAL_DAILY_LIMIT),
    ).fetchall()
    by_day: dict[str, list[tuple[int, str]]] = {}
    for row in rows:
        state = decode_affective_state(row["state_json"])
        if (type(row["id"]) is not int or row["id"] <= 0
                or state is None or not {"curiosity", "fear"} <= state.keys()
                or not _evidence_text(row["source"], 40)
                or not _evidence_text(row["event_label"], 120)):
            continue
        try:
            stamp = datetime.fromisoformat(row["created_at"])
            # record_affective_snapshot uses UTC. Reject ambiguous legacy/local
            # clocks rather than attributing them to the wrong calendar day.
            if stamp.utcoffset() != timedelta(0) or stamp > now or not start <= stamp.date() <= today:
                continue
        except (TypeError, ValueError, OverflowError):
            continue
        delta = state["curiosity"] - state["fear"]
        vote = "curious" if delta > 0 else "cautious" if delta < 0 else "mixed"
        by_day.setdefault(stamp.date().isoformat(), []).append((row["id"], vote))

    daily = [{"date": day, "tendency": _majority([v for _, v in samples]),
              "evidence_ids": [identifier for identifier, _ in samples]}
             for day, samples in sorted(by_day.items())]
    span = ((datetime.fromisoformat(daily[-1]["date"]).date()
             - datetime.fromisoformat(daily[0]["date"]).date()).days if daily else 0)
    idle = ((today - datetime.fromisoformat(daily[-1]["date"]).date()).days if daily else None)
    # The current day counts once, and absence is not an implicit neutral vote.
    sufficient = (len(daily) >= LONGITUDINAL_MIN_DAYS and span >= LONGITUDINAL_MIN_SPAN_DAYS
                  and idle is not None and idle <= LONGITUDINAL_MAX_IDLE_DAYS)
    return {
        "simulated": True, "permanent_trait": False, "window_days": LONGITUDINAL_WINDOW_DAYS,
        "observed_days": len(daily), "span_days": span, "idle_days": idle,
        "minimum_observed_days": LONGITUDINAL_MIN_DAYS,
        "minimum_span_days": LONGITUDINAL_MIN_SPAN_DAYS,
        "maximum_idle_days": LONGITUDINAL_MAX_IDLE_DAYS,
        "sufficient_evidence": sufficient,
        "tendency": _majority([day["tendency"] for day in daily]) if sufficient else "undetermined",
        "daily_evidence": daily,
    }


def suggested_initiative(db, user_id: str) -> dict[str, Any]:
    """On-demand preview only. Never run an experiment or create a goal."""
    from learning.causal_learning import suggest_supervised_learning_agenda

    profile = simulated_disposition(list_affective_history(db, user_id, 20))
    longitudinal = longitudinal_disposition(db, user_id)
    result = {"disposition": profile, "longitudinal_disposition": longitudinal,
              "initiative_basis": "recent_only", "question": None, "read_only": True,
              "requires_supervisor_approval": True}
    if longitudinal["sufficient_evidence"]:
        if longitudinal["tendency"] != profile["tendency"] or longitudinal["tendency"] == "mixed":
            # Neither a transient state nor a historical trend should override
            # contrary evidence. Let the supervisor choose whether to explore.
            result["initiative_basis"] = "conflicting_or_mixed_evidence"
            return result
        result["initiative_basis"] = "longitudinal_confirmed"
    if profile["initiative"] == "wait":
        return result
    agenda = suggest_supervised_learning_agenda(db, user_id, limit=1)["agenda"]
    if agenda:
        item = agenda[0]
        result["question"] = {
            "source_kind": item["kind"], "source_id": item["source_id"], "topic": item["topic"],
            "prompt": ("Quelle observation pourrait nous aider à vérifier cette idée ?"
                       if profile["tendency"] == "curious"
                       else "Veux-tu examiner ce point ensemble avant de poursuivre ?"),
        }
    return result
