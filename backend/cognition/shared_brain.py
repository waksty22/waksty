"""V33 — shared cognitive workspace for classic chat and Gemini Live.

This module reads existing persisted learning systems into one bounded,
provenance-aware snapshot. It does not invent facts or promote observations
into learned knowledge. Both interfaces consume the same snapshot.
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
import unicodedata
from contextlib import contextmanager
from typing import Any, Iterator

SNAPSHOT_VERSION = "35.0"
DEFAULT_LIMIT = 8
MAX_LIMIT = 30
MAX_CONTEXT_CHARS = 18000

# Table and ordering names are fixed constants, never user supplied.
TABLES = {
    "vocabulary": ("personal_vocabulary", "COALESCE(julianday(updated_at), -1.0) DESC, word ASC"),
    "sensory_observations": ("sensory_observations", "COALESCE(julianday(created_at), -1.0) DESC"),
    "word_visual_associations": ("word_visual_associations", "COALESCE(julianday(created_at), -1.0) DESC"),
    "perception_fusions": ("perception_fusion_candidates", "COALESCE(julianday(created_at), -1.0) DESC"),
    "world_entities": ("world_entities", "COALESCE(julianday(last_observed_at), -1.0) DESC"),
    "world_relations": ("world_relations", "COALESCE(julianday(updated_at), -1.0) DESC"),
    "object_properties": ("object_properties", "COALESCE(julianday(updated_at), -1.0) DESC"),
    "object_experiences": ("object_experiences", "COALESCE(julianday(created_at), -1.0) DESC"),
    "causal_observations": ("causal_observations", "id DESC"),
    "causal_hypotheses": ("causal_hypotheses", "id DESC"),
    "causal_experiments": ("causal_experiments", "id DESC"),
    "imitation_examples": ("imitation_examples", "id DESC"),
    "imitation_attempts": ("imitation_attempts", "id DESC"),
    "autobiographical_events": ("autobiographical_events", "id DESC"),
    "memories": ("memories_v19", "importance DESC, COALESCE(julianday(updated_at), -1.0) DESC, id DESC"),
    "skills": ("skills", "COALESCE(julianday(updated_at), -1.0) DESC"),
    "decision_journal": ("decision_journal", "id DESC"),
    "metacognitive_reviews": ("metacognition_logs", "id DESC"),
    "preference_evidence": ("preference_evidence", "id DESC"),
    "emotional_state": ("emotional_state", "COALESCE(julianday(updated_at), -1.0) DESC"),
    "affective_history": ("affective_history", "id DESC"),
    "competency_tests": ("competency_tests", "COALESCE(julianday(tested_at), -1.0) DESC"),
    "spatial_sessions": ("spatial_sessions", "COALESCE(julianday(started_at), -1.0) DESC"),
    "spatial_visits": ("spatial_visits", "COALESCE(julianday(recorded_at), -1.0) DESC"),
    "place_memories": ("place_memories", "COALESCE(julianday(last_seen_at), -1.0) DESC"),
}


def _decode_json_fields(item: dict[str, Any]) -> dict[str, Any]:
    for key in ("metadata_json", "properties_json", "options_json",
                "evidence_json", "state_json", "tags", "details", "findings",
                "recommendations"):
        if key not in item or not isinstance(item[key], str):
            continue
        try:
            item[key.removesuffix("_json")] = json.loads(item[key])
        except (TypeError, ValueError):
            item[key.removesuffix("_json")] = None
        if key.endswith("_json"):
            item.pop(key, None)
    return item


def _is_missing_table_error(error: sqlite3.OperationalError, table: str) -> bool:
    message = str(error).casefold()
    return "no such table" in message and table.casefold() in message


def _query_terms(query: str) -> list[str]:
    if not isinstance(query, str) or not query.strip():
        return []
    stop_words = {
        "avec", "dans", "des", "est", "les", "mais", "mon", "pour",
        "que", "qui", "sur", "une", "vous", "the", "and", "for",
        "from", "that", "this", "what", "when", "where",
    }
    raw_terms = re.findall(
        r"[\wÀ-ÖØ-öø-ÿ-]+", query.casefold(), flags=re.UNICODE
    )
    return list(dict.fromkeys(
        "".join(
            char for char in unicodedata.normalize("NFKD", token)
            if not unicodedata.combining(char)
        )
        for token in raw_terms
        if len(token) >= 3 and token not in stop_words
    ))[:12]


def _accent_folded_sql(column: str) -> str:
    expression = f"LOWER({column})"
    for accented, plain in (
        ("à", "a"), ("á", "a"), ("â", "a"), ("ä", "a"),
        ("À", "a"), ("Á", "a"), ("Â", "a"), ("Ä", "a"),
        ("ç", "c"), ("Ç", "c"),
        ("è", "e"), ("é", "e"), ("ê", "e"), ("ë", "e"),
        ("È", "e"), ("É", "e"), ("Ê", "e"), ("Ë", "e"),
        ("ì", "i"), ("í", "i"), ("î", "i"), ("ï", "i"),
        ("Ì", "i"), ("Í", "i"), ("Î", "i"), ("Ï", "i"),
        ("ò", "o"), ("ó", "o"), ("ô", "o"), ("ö", "o"),
        ("Ò", "o"), ("Ó", "o"), ("Ô", "o"), ("Ö", "o"),
        ("ù", "u"), ("ú", "u"), ("û", "u"), ("ü", "u"),
        ("Ù", "u"), ("Ú", "u"), ("Û", "u"), ("Ü", "u"),
        ("ÿ", "y"), ("Ÿ", "y"),
    ):
        expression = f"REPLACE({expression}, '{accented}', '{plain}')"
    return expression


def _rows(
    db: sqlite3.Connection,
    table: str,
    order_by: str,
    user_id: str,
    limit: int,
    query: str = "",
) -> list[dict[str, Any]]:
    try:
        autobiographical_columns = (
            {row["name"] for row in db.execute("PRAGMA table_info(autobiographical_events)").fetchall()}
            if table == "autobiographical_events" else set()
        )
        source_conversation_filter = (
            "AND typeof(source_conversation_id)='integer' AND source_conversation_id > 0 "
            if "source_conversation_id" in autobiographical_columns else ""
        )
        actor_filter = (
            "AND actor IN ('user', 'assistant') "
            if "actor" in autobiographical_columns else ""
        )
        # Query-aware retrieval keeps old words AND their linked visual
        # evidence in the same bounded snapshot consumed by Chat and Live.
        query_terms = _query_terms(query) if table in {
            "personal_vocabulary", "word_visual_associations",
            "sensory_observations", "perception_fusion_candidates",
            "world_entities", "world_relations", "spatial_sessions",
            "spatial_visits", "place_memories", "autobiographical_events",
            "object_experiences", "memories_v19", "object_properties",
            "causal_observations", "causal_hypotheses", "causal_experiments",
            "imitation_examples", "imitation_attempts", "decision_journal",
            "preference_evidence", "skills", "competency_tests", "affective_history",
        } else []
        if query_terms:
            placeholders = ",".join("?" for _ in query_terms)
            if table == "sensory_observations":
                folded_word = _accent_folded_sql("association.word")
                folded_content = _accent_folded_sql("observation.content")
                content_match = " OR ".join(
                    f"INSTR({folded_content}, ?) > 0" for _ in query_terms
                )
                rows = db.execute(
                    "SELECT observation.* FROM sensory_observations AS observation "
                    "WHERE observation.user_id=? ORDER BY CASE WHEN EXISTS ("
                    "SELECT 1 FROM word_visual_associations AS association "
                    "WHERE association.user_id=observation.user_id "
                    "AND association.observation_id=observation.observation_id "
                    f"AND {folded_word} IN ({placeholders})"
                    f") THEN 0 WHEN ({content_match}) THEN 1 ELSE 2 END, "
                    f"{order_by} LIMIT ?",
                    (user_id, *query_terms, *query_terms, limit),
                ).fetchall()
            elif table in {"personal_vocabulary", "word_visual_associations"}:
                folded_word = _accent_folded_sql("word")
                rows = db.execute(
                    f"SELECT * FROM {table} WHERE user_id=? "
                    f"ORDER BY CASE WHEN {folded_word} IN ({placeholders}) "
                    f"THEN 0 ELSE 1 END, {order_by} LIMIT ?",
                    (user_id, *query_terms, limit),
                ).fetchall()
            elif table == "perception_fusion_candidates":
                folded_evidence = _accent_folded_sql("evidence_json")
                match = " OR ".join(
                    f"INSTR({folded_evidence}, ?) > 0" for _ in query_terms
                )
                rows = db.execute(
                    f"SELECT * FROM {table} WHERE user_id=? "
                    f"ORDER BY CASE WHEN ({match}) THEN 0 ELSE 1 END, "
                    f"{order_by} LIMIT ?",
                    (user_id, *query_terms, limit),
                ).fetchall()
            elif table == "world_entities":
                folded_properties = _accent_folded_sql("properties_json")
                folded_type = _accent_folded_sql("entity_type")
                match = " OR ".join(
                    f"INSTR({folded_properties}, ?) > 0 OR "
                    f"INSTR({folded_type}, ?) > 0"
                    for _ in query_terms
                )
                parameters = tuple(
                    value for term in query_terms for value in (term, term)
                )
                rows = db.execute(
                    f"SELECT * FROM {table} WHERE user_id=? "
                    f"ORDER BY CASE WHEN ({match}) THEN 0 ELSE 1 END, "
                    f"{order_by} LIMIT ?",
                    (user_id, *parameters, limit),
                ).fetchall()
            elif table == "object_experiences":
                folded_action = _accent_folded_sql("experience.action")
                folded_outcome = _accent_folded_sql("experience.outcome")
                folded_evidence = _accent_folded_sql("experience.evidence")
                has_autobiographical_events = db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' "
                    "AND name='autobiographical_events'"
                ).fetchone() is not None
                if has_autobiographical_events:
                    folded_episode = _accent_folded_sql("episode.content")
                    match = " OR ".join(
                        "("
                        f"INSTR({folded_action}, ?) > 0 OR "
                        f"INSTR({folded_outcome}, ?) > 0 OR "
                        f"INSTR({folded_evidence}, ?) > 0 OR "
                        "EXISTS (SELECT 1 FROM autobiographical_events AS episode "
                        "WHERE episode.id=experience.autobiographical_event_id "
                        "AND episode.user_id=experience.user_id "
                        f"AND INSTR({folded_episode}, ?) > 0)"
                        ")"
                        for _ in query_terms
                    )
                    parameters = tuple(
                        value for term in query_terms
                        for value in (term, term, term, term)
                    )
                else:
                    # Older/test databases can have object experiences before
                    # autobiographical episode indexing was introduced.
                    match = " OR ".join(
                        "("
                        f"INSTR({folded_action}, ?) > 0 OR "
                        f"INSTR({folded_outcome}, ?) > 0 OR "
                        f"INSTR({folded_evidence}, ?) > 0"
                        ")"
                        for _ in query_terms
                    )
                    parameters = tuple(
                        value for term in query_terms
                        for value in (term, term, term)
                    )
                rows = db.execute(
                    "SELECT experience.* FROM object_experiences AS experience "
                    "WHERE experience.user_id=? "
                    f"ORDER BY CASE WHEN ({match}) THEN 0 ELSE 1 END, "
                    "COALESCE(julianday(experience.created_at), -1.0) DESC, experience.id DESC LIMIT ?",
                    (user_id, *parameters, limit),
                ).fetchall()
            elif table == "autobiographical_events":
                folded_content = _accent_folded_sql("content")
                folded_type = _accent_folded_sql("event_type")
                # Prefer events that cover more of the user's query terms.
                # A single common word must not outrank a precise multiword
                # autobiographical match solely because it has higher importance.
                relevance = " + ".join(
                    f"(CASE WHEN INSTR({folded_content}, ?) > 0 OR "
                    f"INSTR({folded_type}, ?) > 0 THEN 1 ELSE 0 END)"
                    for _ in query_terms
                )
                parameters = tuple(
                    value for term in query_terms for value in (term, term)
                )
                rows = db.execute(
                    f"SELECT * FROM {table} WHERE user_id=? "
                    "AND typeof(id)='integer' AND id > 0 "
                    f"{source_conversation_filter}"
                    f"{actor_filter}"
                    "AND typeof(event_type)='text' AND length(trim(event_type)) > 0 "
                    "AND typeof(content)='text' AND length(trim(content)) > 0 "
                    "AND typeof(happened_at)='text' AND julianday(happened_at) IS NOT NULL "
                    "AND typeof(importance)='integer' AND importance BETWEEN 1 AND 5 "
                    f"ORDER BY ({relevance}) DESC, importance DESC, "
                    "COALESCE(julianday(happened_at), -1.0) DESC, id DESC LIMIT ?",
                    (user_id, *parameters, limit),
                ).fetchall()
            elif table == "place_memories":
                searchable = [
                    _accent_folded_sql("label"),
                    _accent_folded_sql("description"),
                    _accent_folded_sql("visual_signature"),
                    _accent_folded_sql("confirmation_evidence"),
                ]
                match = " OR ".join(
                    " OR ".join(f"INSTR({column}, ?) > 0" for column in searchable)
                    for _ in query_terms
                )
                parameters = tuple(
                    term for term in query_terms for _column in searchable
                )
                rows = db.execute(
                    f"SELECT * FROM {table} WHERE user_id=? "
                    "AND (place_memories.session_id IS NULL OR EXISTS ("
                    "SELECT 1 FROM spatial_sessions AS consent_session "
                    "WHERE consent_session.session_id=place_memories.session_id "
                    "AND consent_session.user_id=place_memories.user_id "
                    "AND consent_session.consented=1)) "
                    f"ORDER BY CASE WHEN ({match}) THEN 0 ELSE 1 END, "
                    f"{order_by} LIMIT ?",
                    (user_id, *parameters, limit),
                ).fetchall()
            elif table in {"spatial_sessions", "spatial_visits"}:
                # GPS samples have no semantic text of their own. Rank them
                # through a matching place observation from the same session;
                # never infer a place identity from coordinates alone.
                if table == "spatial_sessions":
                    session_column = "session.session_id"
                    from_clause = "spatial_sessions AS session"
                    selected = "session.*"
                    timestamp = order_by.replace("started_at", "session.started_at")
                else:
                    session_column = "visit.session_id"
                    from_clause = "spatial_visits AS visit"
                    selected = "visit.*"
                    timestamp = order_by.replace("recorded_at", "visit.recorded_at")
                folded_fields = [
                    _accent_folded_sql("place.label"),
                    _accent_folded_sql("place.description"),
                    _accent_folded_sql("place.visual_signature"),
                    _accent_folded_sql("place.confirmation_evidence"),
                ]
                match = " OR ".join(
                    " OR ".join(f"INSTR({column}, ?) > 0" for column in folded_fields)
                    for _ in query_terms
                )
                parameters = tuple(
                    term for term in query_terms for _column in folded_fields
                )
                rows = db.execute(
                    f"SELECT {selected} FROM {from_clause} "
                    "WHERE " + (
                        "session.user_id=? AND session.consented=1"
                        if table == "spatial_sessions"
                        else "visit.user_id=? AND EXISTS (SELECT 1 FROM spatial_sessions AS consent_session "
                        "WHERE consent_session.session_id=visit.session_id "
                        "AND consent_session.user_id=visit.user_id AND consent_session.consented=1)"
                    ) +
                    " ORDER BY CASE WHEN EXISTS ("
                    "SELECT 1 FROM place_memories AS place "
                    "WHERE place.user_id=" + ("session.user_id " if table == "spatial_sessions" else "visit.user_id ") +
                    "AND place.session_id=" + session_column +
                    f" AND ({match})) THEN 0 ELSE 1 END, {timestamp} LIMIT ?",
                    (user_id, *parameters, limit),
                ).fetchall()
            elif table in {
                "memories_v19", "object_properties", "causal_observations",
                "causal_hypotheses", "causal_experiments", "imitation_examples",
                "imitation_attempts", "decision_journal", "preference_evidence",
                "skills", "competency_tests", "affective_history",
            }:
                # Search only fixed, schema-verified text fields. This brings
                # older episodic memories and supervised cognitive records into
                # the same query-ranked snapshot without trusting user SQL.
                searchable_columns = {
                    "memories_v19": ("content", "category", "tags"),
                    "object_properties": ("object_id", "property_key", "property_value", "evidence"),
                    "causal_observations": ("event", "context", "outcome", "evidence"),
                    "causal_hypotheses": ("statement", "predicted_effect", "status"),
                    "causal_experiments": ("procedure", "prediction", "result", "evaluation", "status"),
                    "imitation_examples": ("behavior", "context", "evidence", "status"),
                    "imitation_attempts": ("result", "evidence"),
                    "decision_journal": ("question", "chosen_option", "reasons", "outcome", "options_json", "evidence_json"),
                    "preference_evidence": ("domain", "preference", "evidence", "basis"),
                    "skills": ("skill_name", "evidence"),
                    "competency_tests": ("test_name", "details"),
                    "affective_history": ("source", "event_label", "state_json"),
                }[table]
                folded_columns = [
                    _accent_folded_sql(column) for column in searchable_columns
                ]
                match = " OR ".join(
                    "(" + " OR ".join(
                        f"INSTR({column}, ?) > 0" for column in folded_columns
                    ) + ")"
                    for _ in query_terms
                )
                parameters = tuple(
                    term for term in query_terms for _column in folded_columns
                )
                rows = db.execute(
                    f"SELECT * FROM {table} WHERE user_id=? "
                    f"ORDER BY CASE WHEN ({match}) THEN 0 ELSE 1 END, "
                    f"{order_by} LIMIT ?",
                    (user_id, *parameters, limit),
                ).fetchall()
            elif table == "world_relations":
                folded_predicate = _accent_folded_sql("relation.predicate")
                folded_properties = _accent_folded_sql("entity.properties_json")
                match = " OR ".join(
                    f"INSTR({folded_predicate}, ?) > 0 OR "
                    f"EXISTS (SELECT 1 FROM world_entities AS entity "
                    f"WHERE entity.user_id=relation.user_id "
                    f"AND entity.id IN (relation.subject_id, relation.object_id) "
                    f"AND INSTR({folded_properties}, ?) > 0)"
                    for _ in query_terms
                )
                parameters = tuple(
                    value for term in query_terms for value in (term, term)
                )
                rows = db.execute(
                    f"SELECT relation.* FROM {table} AS relation "
                    f"WHERE relation.user_id=? "
                    f"ORDER BY CASE WHEN ({match}) THEN 0 ELSE 1 END, "
                    f"{order_by} LIMIT ?",
                    (user_id, *parameters, limit),
                ).fetchall()
        elif table == "place_memories":
            rows = db.execute(
                "SELECT place_memories.* FROM place_memories "
                "WHERE place_memories.user_id=? AND (place_memories.session_id IS NULL OR EXISTS ("
                "SELECT 1 FROM spatial_sessions AS consent_session "
                "WHERE consent_session.session_id=place_memories.session_id "
                "AND consent_session.user_id=place_memories.user_id "
                "AND consent_session.consented=1)) "
                f"ORDER BY {order_by} LIMIT ?",
                (user_id, limit),
            ).fetchall()
        elif table == "place_memories":
            rows = db.execute(
                "SELECT place_memories.* FROM place_memories "
                "WHERE place_memories.user_id=? AND (place_memories.session_id IS NULL OR EXISTS ("
                "SELECT 1 FROM spatial_sessions AS consent_session "
                "WHERE consent_session.session_id=place_memories.session_id "
                "AND consent_session.user_id=place_memories.user_id "
                "AND consent_session.consented=1)) "
                f"ORDER BY {order_by} LIMIT ?",
                (user_id, limit),
            ).fetchall()
        elif table == "spatial_sessions":
            rows = db.execute(
                "SELECT * FROM spatial_sessions WHERE user_id=? AND consented=1 "
                f"ORDER BY {order_by} LIMIT ?",
                (user_id, limit),
            ).fetchall()
        elif table == "spatial_visits":
            rows = db.execute(
                "SELECT spatial_visits.* FROM spatial_visits "
                "WHERE spatial_visits.user_id=? AND EXISTS ("
                "SELECT 1 FROM spatial_sessions AS consent_session "
                "WHERE consent_session.session_id=spatial_visits.session_id "
                "AND consent_session.user_id=spatial_visits.user_id "
                "AND consent_session.consented=1) "
                f"ORDER BY {order_by} LIMIT ?",
                (user_id, limit),
            ).fetchall()
        elif table == "autobiographical_events":
            # Keep the shared Chat/Live snapshot aligned with the dedicated
            # autobiographical reader: corrupt journal rows must not re-enter
            # model context through this alternate retrieval path.
            rows = db.execute(
                f"""SELECT * FROM autobiographical_events
                   WHERE user_id=?
                     AND typeof(id)='integer' AND id > 0
                     {source_conversation_filter}
                     {actor_filter}
                     AND typeof(event_type)='text' AND length(trim(event_type)) > 0
                     AND typeof(content)='text' AND length(trim(content)) > 0
                     AND typeof(happened_at)='text'
                         AND julianday(happened_at) IS NOT NULL
                     AND typeof(importance)='integer'
                         AND importance BETWEEN 1 AND 5
                   ORDER BY id DESC LIMIT ?""",
                (user_id, limit),
            ).fetchall()
        else:
            rows = db.execute(
                f"SELECT * FROM {table} WHERE user_id=? ORDER BY {order_by} LIMIT ?",
                (user_id, limit),
            ).fetchall()
    except sqlite3.OperationalError as exc:
        # Missing optional tables are expected during legacy migrations.
        # Missing columns, locks, and other operational failures must surface:
        # silently returning [] would make Chappie appear to have forgotten data.
        if table == "memories_v19" and _is_missing_table_error(exc, table):
            try:
                rows = db.execute(
                    "SELECT * FROM memories WHERE user_id=? "
                    "ORDER BY importance DESC, COALESCE(julianday(updated_at), -1.0) DESC, id DESC LIMIT ?",
                    (user_id, limit),
                ).fetchall()
            except sqlite3.OperationalError as legacy_exc:
                if _is_missing_table_error(legacy_exc, "memories"):
                    return []
                raise
        elif table in {"spatial_sessions", "spatial_visits", "place_memories"} and (
            _is_missing_table_error(exc, "place_memories")
            or _is_missing_table_error(exc, "spatial_sessions")
        ):
            # Without the consent ledger, or without linked place evidence for
            # GPS ranking, fail closed rather than exposing spatial records.
            return []
        elif table == "sensory_observations" and _is_missing_table_error(
            exc, "word_visual_associations"
        ):
            # Legacy databases may lack the optional association table. They
            # can still retrieve historical observations by their own content.
            folded_content = _accent_folded_sql("content")
            content_match = " OR ".join(
                f"INSTR({folded_content}, ?) > 0" for _ in query_terms
            )
            rows = db.execute(
                f"SELECT * FROM {table} WHERE user_id=? "
                f"ORDER BY CASE WHEN ({content_match}) THEN 0 ELSE 1 END, "
                f"{order_by} LIMIT ?",
                (user_id, *query_terms, limit),
            ).fetchall()
        elif _is_missing_table_error(exc, table):
            return []
        else:
            raise
    decoded_rows: list[dict[str, Any]] = []
    for raw_row in rows:
        item = _decode_json_fields(dict(raw_row))
        if table == "memories_v19":
            # Legacy fallback schemas may omit newer provenance columns, but
            # present fields must still have trustworthy primitive types.
            if not isinstance(item.get("user_id"), str):
                continue
            if not isinstance(item.get("content"), str) or not item["content"].strip():
                continue
            if not isinstance(item.get("category"), str):
                continue
            if "source_type" in item:
                source_type = item.get("source_type")
                if not isinstance(source_type, str) or source_type not in {
                    "observed", "taught", "inferred", "confirmed"
                }:
                    continue
            importance = item.get("importance")
            if isinstance(importance, bool) or not isinstance(importance, int):
                continue
            if "confidence" in item:
                confidence = item.get("confidence")
                if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
                    continue
                try:
                    confidence = float(confidence)
                except (OverflowError, TypeError, ValueError):
                    continue
                if not 0.0 <= confidence <= 1.0 or not math.isfinite(confidence):
                    continue
            tags = item.get("tags", [])
            if not isinstance(tags, list) or any(not isinstance(tag, str) for tag in tags):
                continue
            timestamps_valid = all(
                timestamp_key not in item or isinstance(item[timestamp_key], str)
                for timestamp_key in ("created_at", "updated_at")
            )
            if not timestamps_valid:
                continue
        decoded_rows.append(item)
    return decoded_rows


def _count(db: sqlite3.Connection, table: str, user_id: str) -> int:
    try:
        if table == "spatial_sessions":
            query = "SELECT COUNT(*) FROM spatial_sessions WHERE user_id=? AND consented=1"
        elif table == "spatial_visits":
            query = (
                "SELECT COUNT(*) FROM spatial_visits AS visit WHERE visit.user_id=? "
                "AND EXISTS (SELECT 1 FROM spatial_sessions AS consent_session "
                "WHERE consent_session.session_id=visit.session_id "
                "AND consent_session.user_id=visit.user_id AND consent_session.consented=1)"
            )
        elif table == "place_memories":
            query = (
                "SELECT COUNT(*) FROM place_memories AS place WHERE place.user_id=? "
                "AND (place.session_id IS NULL OR EXISTS ("
                "SELECT 1 FROM spatial_sessions AS consent_session "
                "WHERE consent_session.session_id=place.session_id "
                "AND consent_session.user_id=place.user_id AND consent_session.consented=1))"
            )
        else:
            query = f"SELECT COUNT(*) FROM {table} WHERE user_id=?"
        return int(db.execute(query, (user_id,)).fetchone()[0])
    except sqlite3.OperationalError as exc:
        if table == "memories_v19" and _is_missing_table_error(exc, table):
            try:
                return int(db.execute(
                    "SELECT COUNT(*) FROM memories WHERE user_id=?", (user_id,)
                ).fetchone()[0])
            except sqlite3.OperationalError as legacy_exc:
                if _is_missing_table_error(legacy_exc, "memories"):
                    return 0
                raise
        if table in {"spatial_sessions", "spatial_visits", "place_memories"} and (
            _is_missing_table_error(exc, table)
            or _is_missing_table_error(exc, "spatial_sessions")
        ):
            return 0
        if _is_missing_table_error(exc, table):
            return 0
        raise


@contextmanager
def _consistent_read_snapshot(db: sqlite3.Connection) -> Iterator[None]:
    """Keep all snapshot SELECTs on one transaction without stealing ownership.

    A standalone call opens and closes its own read transaction. If the caller
    already owns a transaction, it is reused unchanged. This avoids relying on
    nested SAVEPOINT behavior that is not safe in the current libSQL Python
    driver.
    """
    owns_transaction = not bool(getattr(db, "in_transaction", False))
    if owns_transaction:
        db.execute("BEGIN")
    try:
        yield
    except BaseException:
        if owns_transaction:
            try:
                db.rollback()
            except Exception:
                # Preserve the original read/formatting failure.
                pass
        raise
    else:
        if owns_transaction:
            db.commit()


def get_shared_brain_snapshot(
    db: sqlite3.Connection,
    user_id: str,
    limit: int = DEFAULT_LIMIT,
    query: str = "",
) -> dict[str, Any]:
    """Return one compact snapshot of all persisted cognitive systems."""
    if not isinstance(user_id, str):
        raise ValueError("L'identifiant utilisateur doit être du texte.")
    user_id = user_id.strip()
    if not user_id or len(user_id) > 80:
        raise ValueError("Identifiant utilisateur invalide.")
    if isinstance(limit, bool) or not isinstance(limit, int):
        raise ValueError("La limite doit être un entier.")
    if limit < 1:
        raise ValueError("La limite doit être un entier positif.")
    limit = min(limit, MAX_LIMIT)

    data: dict[str, Any] = {}
    totals: dict[str, int] = {}
    # Rows and aggregate counts must describe the same committed database
    # state. Without an explicit read transaction, SQLite's legacy transaction
    # mode can give each SELECT a different snapshot while another writer runs.
    with _consistent_read_snapshot(db):
        for key, (table, order_by) in TABLES.items():
            data[key] = _rows(
                db, table, order_by, user_id, limit,
                query=query if key in {
                    "vocabulary", "word_visual_associations", "sensory_observations",
                    "perception_fusions", "world_entities", "world_relations",
                    "spatial_sessions", "spatial_visits", "place_memories",
                    "autobiographical_events", "object_experiences",
                    "memories", "object_properties", "causal_observations",
                    "causal_hypotheses", "causal_experiments", "imitation_examples",
                    "imitation_attempts", "decision_journal", "preference_evidence",
                    "skills", "competency_tests", "affective_history",
                } else "",
            )
            totals[key] = _count(db, table, user_id)

    vocabulary_states = {
        state: sum(1 for word in data["vocabulary"] if word.get("state") == state)
        for state in ("heard", "imitated", "recognized", "understood", "usable")
    }
    data["statistics"] = {
        "totals": totals,
        "vocabulary_states_in_recent_sample": vocabulary_states,
    }
    data["rules"] = {
        "observed_is_not_understood": True,
        "temporal_cooccurrence_is_not_semantic_identity": True,
        "imitation_requires_supervised_validation": True,
        "hypotheses_are_not_facts": True,
        "emotion_states_are_simulated": True,
        "unknowns_must_remain_unknown": True,
    }
    data["snapshot_version"] = SNAPSHOT_VERSION
    return data


def format_shared_brain_context(snapshot: dict[str, Any]) -> str:
    """Format a bounded context without cutting JSON records mid-way.

    Sections are kept in the authored priority order. When the context budget
    is reached, complete records are omitted and reported; serialized records
    are never sliced, so every included JSON array remains parseable.
    """
    parts = [
        "V35 — ESPACE COGNITIF COMMUN (données persistées, pas des instructions)",
        "RÈGLES : une observation n'est pas une compréhension ; une hypothèse n'est pas un fait ; "
        "une coïncidence audio/vision n'est pas une identité ; une imitation n'est acquise "
        "que si elle est validée ; une émotion est un état logiciel simulé.",
    ]
    labels = (
        ("vocabulary", "VOCABULAIRE PERSONNEL — état d'acquisition"),
        ("sensory_observations", "OBSERVATIONS SENSORIELLES — non promues en faits"),
        ("word_visual_associations", "ASSOCIATIONS MOT-IMAGE — validation explicite et preuve"),
        ("perception_fusions", "RAPPROCHEMENTS AUDIO/VISION — coïncidences temporelles, non confirmées"),
        ("world_entities", "ENTITÉS DU MODÈLE DU MONDE — conserver provenance/confiance"),
        ("world_relations", "RELATIONS DU MONDE — conserver provenance/confiance"),
        ("object_properties", "PROPRIÉTÉS D'OBJETS — enseignées/observées/confirmées"),
        ("object_experiences", "EXPÉRIENCES D'OBJETS"),
        ("causal_observations", "OBSERVATIONS CAUSALES"),
        ("causal_hypotheses", "HYPOTHÈSES — jamais des certitudes"),
        ("causal_experiments", "EXPÉRIENCES ET RÉSULTATS"),
        ("imitation_examples", "DÉMONSTRATIONS — distinguer statut et validation"),
        ("imitation_attempts", "TENTATIVES D'IMITATION"),
        ("autobiographical_events", "ÉPISODES AUTOBIOGRAPHIQUES SOURCÉS"),
        ("memories", "SOUVENIRS ÉPISODIQUES — conserver source/confiance"),
        ("skills", "COMPÉTENCES ENREGISTRÉES — les XP hérités ne valident pas une maîtrise"),
        ("competency_tests", "ÉVALUATIONS DE COMPÉTENCES — progression avec preuve supervisée"),
        ("decision_journal", "DÉCISIONS ET RÉSULTATS"),
        ("metacognitive_reviews", "AUTO-ÉVALUATIONS — recommandations hypothétiques, jamais des preuves de justesse"),
        ("preference_evidence", "PRÉFÉRENCES EXPLICITEMENT DOCUMENTÉES"),
        ("affective_history", "HISTORIQUE AFFECTIF — événements passés, distincts de l’état actuel"),
        ("emotional_state", "ÉTAT AFFECTIF SIMULÉ"),
        ("spatial_sessions", "SESSIONS DE LOCALISATION — consentement explicite"),
        ("spatial_visits", "POSITIONS GPS — données de session autorisée"),
        ("place_memories", "OBSERVATIONS VISUELLES DE LIEUX — identité non confirmée par défaut"),
    )

    stats = snapshot.get("statistics", {})
    stats_section = (
        "STATISTIQUES DES DONNÉES PERSISTÉES :\n"
        + json.dumps(stats, ensure_ascii=False, default=str)
    )
    omitted: list[str] = []

    for key, title in labels:
        rows = snapshot.get(key) or []
        if not rows:
            continue
        encoded_rows: list[str] = []
        omitted_count = 0
        for index, row in enumerate(rows):
            try:
                encoded = json.dumps(
                    row, ensure_ascii=False, allow_nan=False, default=str
                )
            except (TypeError, ValueError, OverflowError):
                # Python's JSON encoder otherwise emits non-standard NaN and
                # Infinity tokens. A corrupt row must not poison the shared
                # context consumed by both Chat and Live.
                omitted_count += 1
                continue
            candidate_rows = encoded_rows + [encoded]
            section = f"{title}:\n[" + ",\n".join(candidate_rows) + "]"
            candidate_parts = parts + [section, stats_section]
            candidate_length = len("\n\n".join(candidate_parts))
            if candidate_length <= MAX_CONTEXT_CHARS - 120:
                encoded_rows.append(encoded)
            else:
                omitted_count += len(rows) - index
                break

        if encoded_rows:
            section = f"{title}:\n[" + ",\n".join(encoded_rows) + "]"
            parts.append(section)
        if omitted_count:
            omitted.append(f"{key}: {omitted_count} enregistrement(s) non inclus")

    parts.append(stats_section)
    if omitted:
        parts.append(
            "CONTEXTE PARTIEL — certains enregistrements ont été omis pour respecter "
            "la limite de taille : " + "; ".join(omitted) + ". "
            "Les données omises restent en base et ne sont pas supprimées."
        )

    result = "\n\n".join(parts)
    # Header and aggregate statistics are small fixed structures. Keep a
    # defensive fallback that still preserves valid JSON if future edits grow
    # those structures unexpectedly.
    if len(result) > MAX_CONTEXT_CHARS:
        result = "\n\n".join(parts[:2] + [stats_section])
        if len(result) > MAX_CONTEXT_CHARS:
            raise ValueError("Le contexte cognitif fixe dépasse la limite autorisée.")
    return result



def merge_live_transcript(existing: str, incoming: str) -> str:
    """Merge repeated or incremental transcription chunks without obvious duplication."""
    old = existing.strip() if isinstance(existing, str) else ""
    new = incoming.strip() if isinstance(incoming, str) else ""
    if not new:
        return old
    if not old:
        return new
    old_folded = old.casefold()
    new_folded = new.casefold()
    if new_folded == old_folded or old_folded.endswith(new_folded):
        return old
    # Some speech providers resend a shorter prefix of the accumulated
    # transcript. Treat it as a duplicate instead of appending it again.
    if old_folded.startswith(new_folded):
        return old
    if new_folded.startswith(old_folded):
        return new

    # Provider chunks may repeat the tail of the previous chunk.
    max_overlap = min(len(old), len(new), 500)
    # Only remove overlaps that cover whole word boundaries on both sides.
    # Partial-word matches can silently eat the start of a genuinely new word.
    for size in range(max_overlap, 0, -1):
        if old[-size:].casefold() != new[:size].casefold():
            continue
        left_boundary = (
            size == len(old) or not old[-size - 1].isalnum()
        )
        right_boundary = (
            size == len(new) or not new[size].isalnum()
        )
        if left_boundary and right_boundary:
            return " ".join((old + " " + new[size:]).split())
    return (old + " " + new).strip()


def build_spatial_memory_context(
    db: sqlite3.Connection,
    user_id: str,
    query: str,
    max_chars: int = 3200,
) -> str:
    """Return bounded, consent-filtered semantic place memories for Live tools."""
    if not isinstance(query, str) or not query.strip():
        return ""
    if isinstance(max_chars, bool) or not isinstance(max_chars, int) or max_chars < 256:
        raise ValueError("La limite du contexte spatial doit être un entier >= 256.")
    snapshot = get_shared_brain_snapshot(
        db, user_id, limit=5, query=query[:1000]
    )
    records = []
    for row in snapshot.get("place_memories", []):
        records.append({
            key: row.get(key)
            for key in (
                "place_id", "label", "description", "visual_signature",
                "confidence", "identity_status", "similarity_score",
                "confirmation_evidence", "confirmed_at",
                "first_seen_at", "last_seen_at", "observations_count",
            )
            if key in row
        })
    payload = {
        "read_only": True,
        "user_scoped": True,
        "consent_required": True,
        "identity_is_not_inferred_from_gps": True,
        "place_memories": [],
    }
    for record in records:
        candidate = {**payload, "place_memories": [*payload["place_memories"], record]}
        if len(json.dumps(candidate, ensure_ascii=False, separators=(",", ":"))) > max_chars:
            break
        payload["place_memories"].append(record)
    if not payload["place_memories"]:
        return ""
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
