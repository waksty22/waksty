"""V25 — mémoire autobiographique traçable.

Les épisodes sont des copies indexées des échanges réellement enregistrés.
Aucun résumé généré ni rapprochement sémantique n'est promu en souvenir factuel.
Chaque entrée conserve son identifiant source dans la table conversations.
"""
from __future__ import annotations

import heapq
import json
import re
import sqlite3
import uuid
from datetime import datetime, timezone
import unicodedata
from typing import Any

MODEL_ORIGIN_RULE = (
    "Distingue le savoir général de Gemini des acquis de Chappie. "
    "Une réponse du modèle, même répétée, ne prouve aucun apprentissage."
)


def episode_view(row: Any) -> dict[str, Any]:
    """Never attribute a model reply to the user via a contradictory secondary label."""
    item = dict(row)
    actor = item.get("actor")
    if actor == "assistant" and item.get("event_type") == "user_statement":
        item["event_type"] = "chappie_response"
    elif actor == "user" and item.get("event_type") == "chappie_response":
        item["event_type"] = "user_statement"
    return item


# Match Python str.strip() for all Unicode White_Space characters.
_SQL_STRIP_CHARSET = "char(9)||char(10)||char(11)||char(12)||char(13)||char(28)||char(29)||char(30)||char(31)||char(133)||char(160)||char(5760)||char(8192)||char(8193)||char(8194)||char(8195)||char(8196)||char(8197)||char(8198)||char(8199)||char(8200)||char(8201)||char(8202)||char(8232)||char(8233)||char(8239)||char(8287)||char(12288)||' '"


def _validated_user_id(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("Identifiant utilisateur invalide.")
    value = value.strip()
    if not value or len(value) > 80:
        raise ValueError("Identifiant utilisateur invalide.")
    return value


def _validated_integer(value: Any, field: str, minimum: int = 1) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value < 2**63:
        raise ValueError(f"{field} doit être un entier supérieur ou égal à {minimum}.")
    return value


def _bounded_limit(value: Any, maximum: int, field: str = "Limite") -> int:
    return min(_validated_integer(value, field), maximum)

def _timestamp_sort_key(value: Any) -> float:
    """Convertit un horodatage ISO en instant comparable, quel que soit son offset."""
    if not isinstance(value, str) or not value.strip():
        return float("-inf")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.timestamp()
    except (ValueError, OverflowError, OSError):
        return float("-inf")


def _is_valid_autobiographical_event(item: dict[str, Any]) -> bool:
    """Reject malformed persisted episodes before lexical ranking."""
    for field in ("id", "source_conversation_id"):
        value = item.get(field)
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            return False
    if item.get("actor") not in {"user", "assistant"}:
        return False
    if not isinstance(item.get("event_type"), str) or not item["event_type"].strip():
        return False
    if not isinstance(item.get("content"), str) or not item["content"].strip():
        return False
    if not isinstance(item.get("happened_at"), str) or not item["happened_at"].strip():
        return False
    if _timestamp_sort_key(item["happened_at"]) == float("-inf"):
        return False
    importance = item.get("importance")
    return (
        isinstance(importance, int)
        and not isinstance(importance, bool)
        and 1 <= importance <= 5
    )



def _source_matches_event(
    db: sqlite3.Connection, user_id: str, item: dict[str, Any],
    source_table_exists: bool | None = None,
) -> bool:
    """Verify that a copied episode still matches its same-user source message."""
    if source_table_exists is None:
        source_table_exists = _conversations_table_exists(db)
    if not source_table_exists:
        return True
    source = db.execute(
        """
        SELECT user_id, role, content, created_at
        FROM conversations
        WHERE id=?
        """,
        (item.get("source_conversation_id"),),
    ).fetchone()
    if source is None:
        return False
    content = source["content"]
    return (
        source["user_id"] == user_id
        and source["role"] == item.get("actor")
        and isinstance(content, str)
        and content.strip()[:8000] == item.get("content")
        and source["created_at"] == item.get("happened_at")
    )


def _conversations_table_exists(db: sqlite3.Connection) -> bool:
    """Check source-table availability once per complete recall operation."""
    return db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='conversations'"
    ).fetchone() is not None


def _matching_autobiographical_source_event_ids(
    db: sqlite3.Connection,
    user_id: str,
    items: list[dict[str, Any]],
    source_table_exists: bool | None = None,
) -> set[int]:
    """Validate matching episodes in bounded source-table query batches."""
    if not items:
        return set()
    if source_table_exists is None:
        source_table_exists = _conversations_table_exists(db)
    # Preserve compatibility with isolated callers that have no source table.
    if not source_table_exists:
        return {
            item["id"] for item in items
            if type(item.get("id")) is int and item["id"] > 0
            and type(item.get("source_conversation_id")) is int
            and item["source_conversation_id"] > 0
        }
    # Reject malformed provenance identifiers without aborting the whole recall.
    # An invalid source must never become a trusted autobiographical memory.
    source_ids = []
    for item in items:
        source_id = item.get("source_conversation_id")
        if type(source_id) is int and 0 < source_id <= 2**63 - 1:
            source_ids.append(source_id)
    source_ids = list(dict.fromkeys(source_ids))
    if not source_ids:
        return set()
    # Stay below SQLite's legacy 999-variable limit, even when a remote
    # recall page contains thousands of matching episodes.
    source_by_id: dict[int, Any] = {}
    for offset in range(0, len(source_ids), 400):
        chunk = source_ids[offset:offset + 400]
        placeholders = ",".join("?" for _ in chunk)
        sources = db.execute(
            f"""SELECT id, role, content, created_at
                FROM conversations
                WHERE user_id=? AND id IN ({placeholders})""",
            (user_id, *chunk),
        ).fetchall()
        source_by_id.update({row["id"]: row for row in sources})
    valid_event_ids: set[int] = set()
    for item in items:
        source_id = item.get("source_conversation_id")
        event_id = item.get("id")
        if (type(source_id) is not int or source_id < 1
                or type(event_id) is not int or event_id < 1):
            continue
        source = source_by_id.get(source_id)
        content = source["content"] if source is not None else None
        if (
            source is not None
            and source["role"] == item.get("actor")
            and isinstance(content, str)
            and content.strip()[:8000] == item.get("content")
            and source["created_at"] == item.get("happened_at")
        ):
            valid_event_ids.add(event_id)
    return valid_event_ids


def _source_provenance_filter(
    db: sqlite3.Connection, *, source_table_exists: bool | None = None
) -> str:
    """Filter ungrounded episodes before applying a chronological page limit."""
    if source_table_exists is None:
        source_table_exists = _conversations_table_exists(db)
    if not source_table_exists:
        return ""
    return f"""
        AND typeof(autobiographical_events.source_conversation_id)='integer'
        AND autobiographical_events.source_conversation_id > 0
        AND autobiographical_events.actor IN ('user', 'assistant')
        AND EXISTS (
            SELECT 1 FROM conversations source_message
            WHERE source_message.id=autobiographical_events.source_conversation_id
              AND source_message.user_id=autobiographical_events.user_id
              AND source_message.role=autobiographical_events.actor
              AND typeof(source_message.content)='text'
              AND substr(trim(source_message.content, {_SQL_STRIP_CHARSET}), 1, 8000)=autobiographical_events.content
              AND source_message.created_at=autobiographical_events.happened_at
        )
    """


def _dialogue_filter(has_sources: bool) -> str:
    """Recheck the original turn even when both endpoint copies are authentic."""
    predicate = """
        AND source.actor='user' AND target.actor='assistant'
        AND source.happened_at=target.happened_at
        AND source.source_conversation_id < target.source_conversation_id
    """
    if has_sources:
        predicate += """
            AND NOT EXISTS (
                SELECT 1 FROM conversations intervening
                WHERE intervening.user_id=source.user_id
                  AND intervening.id > source.source_conversation_id
                  AND intervening.id < target.source_conversation_id
            )
        """
    return predicate


def init_autobiographical_tables(db: sqlite3.Connection) -> None:
    db.executescript("""
        CREATE TABLE IF NOT EXISTS autobiographical_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            source_conversation_id INTEGER NOT NULL,
            actor TEXT NOT NULL CHECK(actor IN ('user', 'assistant')),
            event_type TEXT NOT NULL,
            content TEXT NOT NULL,
            happened_at TEXT NOT NULL,
            importance INTEGER NOT NULL DEFAULT 2
                CHECK(importance BETWEEN 1 AND 5),
            created_at TEXT NOT NULL,
            UNIQUE(user_id, source_conversation_id),
            FOREIGN KEY(source_conversation_id)
                REFERENCES conversations(id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_autobio_user_time
            ON autobiographical_events(user_id, happened_at DESC, id DESC);
        CREATE INDEX IF NOT EXISTS idx_autobio_user_actor
            ON autobiographical_events(user_id, actor, id DESC);

        CREATE TABLE IF NOT EXISTS autobiographical_links (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            source_event_id INTEGER NOT NULL,
            target_event_id INTEGER NOT NULL,
            relation_type TEXT NOT NULL
                CHECK(relation_type IN ('same_dialogue_turn')),
            created_at TEXT NOT NULL,
            UNIQUE(user_id, source_event_id, target_event_id, relation_type),
            FOREIGN KEY(source_event_id)
                REFERENCES autobiographical_events(id) ON DELETE CASCADE,
            FOREIGN KEY(target_event_id)
                REFERENCES autobiographical_events(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_autobio_links_user
            ON autobiographical_links(user_id, source_event_id);
    """)


def _id_filter(column: str, ids: list[int], params: list[Any]) -> str:
    """Bind large batches once so ORDER BY and LIMIT apply across all IDs."""
    if not ids:
        return " AND 0"
    if len(ids) > 400:
        params.append(json.dumps(ids))
        return f" AND {column} IN (SELECT value FROM json_each(?))"
    params.extend(ids)
    return f" AND {column} IN (" + ",".join("?" for _ in ids) + ")"


def _unlinked_reply_ids(db: sqlite3.Connection, user_id: str, limit: int) -> list[int]:
    # Also repair missing links for episodes indexed by an earlier batch.
    # Only select bounded, source-grounded assistant turns that have an
    # adjacent indexed user turn; this avoids a full-history link sweep.
    link_candidates = db.execute(
        """
        SELECT assistant_message.id
        FROM conversations assistant_message
        JOIN autobiographical_events assistant_event
          ON assistant_event.user_id=assistant_message.user_id
         AND assistant_event.source_conversation_id=assistant_message.id
         AND assistant_event.actor='assistant'
        LEFT JOIN autobiographical_links existing_link
          ON existing_link.user_id=assistant_event.user_id
         AND existing_link.target_event_id=assistant_event.id
         AND existing_link.relation_type='same_dialogue_turn'
        WHERE assistant_message.user_id=?
          AND assistant_message.role='assistant'
          AND existing_link.id IS NULL
          AND EXISTS (
              SELECT 1
              FROM conversations user_message
              JOIN autobiographical_events user_event
                ON user_event.user_id=user_message.user_id
               AND user_event.source_conversation_id=user_message.id
               AND user_event.actor='user'
              WHERE user_message.user_id=assistant_message.user_id
                AND user_message.role='user'
                AND user_message.id < assistant_message.id
                AND user_message.created_at=assistant_message.created_at
                AND NOT EXISTS (
                    SELECT 1 FROM conversations between_turn
                    WHERE between_turn.user_id=user_message.user_id
                      AND between_turn.id > user_message.id
                      AND between_turn.id < assistant_message.id
                )
          )
        ORDER BY assistant_message.id ASC
        LIMIT ?
        """,
        (user_id, limit),
    ).fetchall()
    return list(dict.fromkeys(int(row["id"]) for row in link_candidates))


def sync_autobiographical_events(
    db: sqlite3.Connection,
    user_id: str,
    limit: int = 500,
    commit: bool = True,
    conversation_ids: list[int] | tuple[int, ...] | None = None,
    include_counts: bool = True,
    *, index_in_sql: bool = False,
) -> dict[str, int]:
    """Indexe les conversations manquantes, ou les sources ciblées d'un tour."""
    user_id = _validated_user_id(user_id)
    limit = _bounded_limit(limit, 2000)
    if not isinstance(commit, bool):
        raise ValueError("commit doit être un booléen.")
    if not isinstance(include_counts, bool):
        raise ValueError("include_counts doit être un booléen.")
    if not isinstance(index_in_sql, bool) or (index_in_sql and conversation_ids is None):
        raise ValueError("L’indexation directe doit cibler un tour confirmé.")
    source_filter = ""
    params: list[Any] = [user_id]
    if conversation_ids is not None:
        if not isinstance(conversation_ids, (list, tuple)) or len(conversation_ids) > 2000:
            raise ValueError("La liste des conversations à indexer est invalide.")
        validated_ids: list[int] = []
        for conversation_id in conversation_ids:
            validated_ids.append(
                _validated_integer(conversation_id, "Identifiant de conversation")
            )
        validated_ids = list(dict.fromkeys(validated_ids))
        source_filter = _id_filter("c.id", validated_ids, params)
    params.append(limit)
    source_sql = f"""
        SELECT c.id, c.role, c.content, c.created_at
        FROM conversations c
        LEFT JOIN autobiographical_events e
          ON e.user_id=c.user_id
         AND e.source_conversation_id=c.id
        WHERE c.user_id=? AND e.id IS NULL
          AND typeof(c.id)='integer' AND c.id > 0
          AND c.role IN ('user', 'assistant')
          AND typeof(c.content)='text' AND length(trim(c.content, {_SQL_STRIP_CHARSET})) > 0
          AND typeof(c.created_at)='text' AND length(trim(c.created_at, {_SQL_STRIP_CHARSET})) > 0
          AND julianday(c.created_at) IS NOT NULL
          {source_filter}
        ORDER BY c.id ASC
        LIMIT ?
        """
    rows = [] if index_in_sql else db.execute(source_sql, params).fetchall()

    # SQLite supports nested SAVEPOINTs, which let this helper roll back only
    # its own indexing batch while preserving a caller-owned transaction.
    # The remote libSQL driver does not reliably retain SAVEPOINTs between
    # requests, so it uses a top-level transaction when this helper owns it;
    # when a caller already owns a libSQL transaction, that caller's context
    # manager is responsible for rolling it back if this helper raises.
    owns_transaction = not bool(getattr(db, "in_transaction", False))
    supports_savepoints = not bool(
        getattr(db, "supports_remote_transactions_only", False)
    )
    # A deferred SQLite transaction cannot upgrade a read snapshot while Chat
    # commits a turn. In the common already-indexed case, discover missing links
    # before BEGIN and avoid even an INSERT ... WHERE 0. The write below
    # independently rechecks source ownership, content and turn adjacency.
    prior_targets = None
    if owns_transaction and conversation_ids is None and not rows:
        prior_targets = _unlinked_reply_ids(db, user_id, limit)
        if not prior_targets:
            return _sync_result(db, user_id, 0, include_counts)

    savepoint = None
    if owns_transaction:
        db.execute("BEGIN")
    elif supports_savepoints:
        savepoint = f"autobiographical_sync_{uuid.uuid4().hex}"
        db.execute(f"SAVEPOINT {savepoint}")
    try:
        inserted = 0
        if index_in_sql:
            # One remote statement instead of a source read and one write per
            # message. Read the actual persisted sources, with the same scope,
            # order, eligibility and size rules as the Python backfill below.
            cursor = db.execute(
                f"""INSERT OR IGNORE INTO autobiographical_events
                    (user_id, source_conversation_id, actor, event_type,
                     content, happened_at, importance, created_at)
                    SELECT ?, id, role,
                           CASE role WHEN 'user' THEN 'user_statement' ELSE 'chappie_response' END,
                           substr(trim(content, {_SQL_STRIP_CHARSET}), 1, 8000),
                           created_at, CASE role WHEN 'user' THEN 3 ELSE 1 END, created_at
                    FROM ({source_sql}) AS turn_sources ORDER BY id ASC""",
                (user_id, *params),
            )
            inserted = max(0, cursor.rowcount)
        pending_events: list[tuple[Any, ...]] = []
        for row in rows:
            actor = row["role"]
            raw_content = row["content"]
            source_id = row["id"]
            created_at = row["created_at"]
            if actor not in {"user", "assistant"} or not isinstance(raw_content, str):
                continue
            if isinstance(source_id, bool) or not isinstance(source_id, int) or source_id < 1:
                continue
            if not isinstance(created_at, str) or not created_at.strip():
                continue
            content = raw_content.strip()
            if not content:
                continue
            event_type = "user_statement" if actor == "user" else "chappie_response"
            importance = 3 if actor == "user" else 1
            pending_events.append((
                user_id, source_id, actor, event_type, content[:8000],
                created_at, importance, created_at,
            ))
        for offset in range(0, len(pending_events), 16):
            batch = pending_events[offset:offset + 16]
            placeholders = ", ".join(["(?, ?, ?, ?, ?, ?, ?, ?)"] * len(batch))
            cursor = db.execute(
                """INSERT OR IGNORE INTO autobiographical_events
                (user_id, source_conversation_id, actor, event_type,
                 content, happened_at, importance, created_at) VALUES """ + placeholders,
                tuple(value for event in batch for value in event),
            )
            inserted += max(0, cursor.rowcount)

        # Un enregistrement ciblé ne doit examiner que les réponses nouvellement
        # indexées : reparcourir tout l'historique à chaque tour rendrait le coût
        # cumulé quadratique. Le rattrapage sans filtre conserve le balayage complet.
        link_params: list[Any] = [user_id]
        # Bound link reconstruction to assistant messages in this batch.
        # A previous batch may already have indexed the matching user message;
        # that is safe because the join below still validates the exact same turn.
        if conversation_ids is not None:
            target_ids = validated_ids
        else:
            target_ids = prior_targets if prior_targets is not None else _unlinked_reply_ids(db, user_id, limit)
        link_filter = _id_filter("assistant_message.id", target_ids, link_params)

        # Relie uniquement deux messages adjacents dans l'historique de CE
        # user. Les IDs de conversations sont globaux : un message d'un autre
        # utilisateur peut légitimement se glisser entre les deux IDs.
        # L'horodatage doit aussi correspondre pour éviter de relier deux tours.
        db.execute(
            f"""
            INSERT OR IGNORE INTO autobiographical_links
                (user_id, source_event_id, target_event_id, relation_type, created_at)
            SELECT u.user_id, u.id, a.id, 'same_dialogue_turn', u.created_at
            FROM conversations user_message
            JOIN conversations assistant_message
              ON assistant_message.user_id=user_message.user_id
             AND assistant_message.id > user_message.id
             AND assistant_message.role='assistant'
             AND assistant_message.created_at=user_message.created_at
            JOIN autobiographical_events u
              ON u.user_id=user_message.user_id
             AND u.source_conversation_id=user_message.id
             AND u.actor='user'
            JOIN autobiographical_events a
              ON a.user_id=assistant_message.user_id
             AND a.source_conversation_id=assistant_message.id
             AND a.actor='assistant'
            WHERE user_message.user_id=?
              AND user_message.role='user'
              {link_filter}
              AND EXISTS (
                  SELECT 1 FROM conversations user_source
                  WHERE user_source.id=u.source_conversation_id
                    AND user_source.user_id=u.user_id
                    AND user_source.role=u.actor
                    AND typeof(user_source.content)='text'
                    AND substr(trim(user_source.content, {_SQL_STRIP_CHARSET}), 1, 8000)=u.content
                    AND user_source.created_at=u.happened_at
              )
              AND EXISTS (
                  SELECT 1 FROM conversations assistant_source
                  WHERE assistant_source.id=a.source_conversation_id
                    AND assistant_source.user_id=a.user_id
                    AND assistant_source.role=a.actor
                    AND typeof(assistant_source.content)='text'
                    AND substr(trim(assistant_source.content, {_SQL_STRIP_CHARSET}), 1, 8000)=a.content
                    AND assistant_source.created_at=a.happened_at
              )
              AND COALESCE((
                  SELECT previous_same_user.role
                  FROM conversations previous_same_user
                  WHERE previous_same_user.user_id=user_message.user_id
                    AND previous_same_user.id < user_message.id
                  ORDER BY previous_same_user.id DESC
                  LIMIT 1
              ), '') != 'user'
              AND NOT EXISTS (
                  SELECT 1
                  FROM conversations between_turn
                  WHERE between_turn.user_id=user_message.user_id
                    AND between_turn.id > user_message.id
                    AND between_turn.id < assistant_message.id
              )
            """,
            link_params,
        )
    except BaseException:
        if owns_transaction:
            try:
                db.rollback()
            except Exception:
                # Preserve the original indexing/linking failure.
                pass
        elif savepoint is not None:
            try:
                db.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
            except Exception:
                pass
            try:
                db.execute(f"RELEASE SAVEPOINT {savepoint}")
            except Exception:
                pass
        raise
    else:
        if savepoint is not None:
            db.execute(f"RELEASE SAVEPOINT {savepoint}")
    if commit:
        db.commit()
    return _sync_result(db, user_id, inserted, include_counts)


def _sync_result(db, user_id: str, inserted: int, include_counts: bool) -> dict[str, int]:
    if not include_counts:
        return {"inserted": inserted}
    stats = autobiographical_statistics(db, user_id)
    return {
        "inserted": inserted,
        "total_events": stats["total_events"],
        "dialogue_links": stats["dialogue_links"],
    }


def list_autobiographical_events(
    db: sqlite3.Connection,
    user_id: str,
    limit: int = 30,
    before_id: int | None = None,
) -> list[dict[str, Any]]:
    user_id = _validated_user_id(user_id)
    limit = _bounded_limit(limit, 100)
    params: list[Any] = [user_id]
    provenance_filter = _source_provenance_filter(db)
    where = "user_id=?" + provenance_filter
    if before_id is not None:
        before_id = _validated_integer(before_id, "Identifiant de pagination")
        cursor = db.execute(
            """
            SELECT julianday(happened_at) AS sort_time
            FROM autobiographical_events
            WHERE user_id=? AND id=?
            """,
            (user_id, before_id),
        ).fetchone()
        # A cursor must belong to this user. Unknown/foreign cursors return
        # no rows rather than silently restarting at the first page.
        if cursor is None:
            return []
        cursor_time = cursor["sort_time"]
        cursor_time = float(cursor_time) if cursor_time is not None else -1.0
        where += (
            " AND (COALESCE(julianday(happened_at), -1.0) < ?"
            " OR (COALESCE(julianday(happened_at), -1.0) = ? AND id < ?))"
        )
        params.extend([cursor_time, cursor_time, before_id])
    params.append(limit)
    rows = db.execute(
        f"""
        SELECT id, source_conversation_id, actor, event_type, content,
               happened_at, importance
        FROM autobiographical_events
        WHERE {where}
          AND typeof(id)='integer' AND id > 0
          AND typeof(source_conversation_id)='integer' AND source_conversation_id > 0
          AND actor IN ('user', 'assistant')
          AND typeof(event_type)='text' AND length(trim(event_type, {_SQL_STRIP_CHARSET})) > 0
          AND typeof(content)='text' AND length(trim(content, {_SQL_STRIP_CHARSET})) > 0
          AND typeof(happened_at)='text' AND julianday(happened_at) IS NOT NULL
          AND typeof(importance)='integer' AND importance BETWEEN 1 AND 5
        ORDER BY julianday(happened_at) DESC, id DESC
        LIMIT ?
        """,
        params,
    ).fetchall()
    # Keep the SQL provenance check before LIMIT and independently verify
    # the returned page against its sources, in one bounded read (<=100 IDs).
    items = [item for row in rows if _is_valid_autobiographical_event(item := episode_view(row))]
    verified = _matching_autobiographical_source_event_ids(
        db, user_id, items, source_table_exists=bool(provenance_filter)
    )
    return [item for item in items if item["id"] in verified]


def _normalize_search_text(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("Le texte à normaliser doit être une chaîne.")
    value = value.casefold().replace("œ", "oe").replace("æ", "ae")
    value = unicodedata.normalize("NFKD", value)
    value = "".join(char for char in value if not unicodedata.combining(char))
    return " ".join(re.findall(r"[a-z0-9]+", value))


_SEARCH_STOPWORDS = {
    "alors", "avec", "avoir", "bien", "cela", "cette", "comme", "dans",
    "depuis", "des", "donc", "elle", "elles", "est", "etre", "fait",
    "faire", "fois", "ici", "leur", "leurs", "mais", "meme", "mon",
    "nous", "notre", "pour", "quand", "quel", "quelle", "quelles",
    "quels", "qui", "quoi", "sans", "ses", "son", "sont", "sous",
    "sur", "tous", "tout", "tres", "une", "vers", "vous", "votre",
    "dans", "les", "des", "aux", "par", "pas", "plus", "que", "qui",
    "une", "un", "le", "la", "de", "du", "et", "ou", "en", "a",
}


# Both ranking keys end in the unique event ID. The heap never compares dictionaries.
_RankedEpisode = tuple[tuple[float, ...], dict[str, Any]]


def _merge_verified_page(
    db: sqlite3.Connection, user_id: str, page_candidates: list[_RankedEpisode],
    ranked: list[_RankedEpisode], limit: int, source_table_exists: bool | None,
) -> bool | None:
    # Only verified episodes can set the cutoff. Check the strongest
    # candidates first, widening batches if sources are missing or edited.
    # A lower-ranked candidate on this page cannot beat a full heap,
    # but a stronger episode on an older page still can.
    page_candidates.sort(key=lambda pair: pair[0], reverse=True)
    if page_candidates and source_table_exists is None:
        source_table_exists = _conversations_table_exists(db)
    offset = 0
    while offset < len(page_candidates):
        if len(ranked) == limit and page_candidates[offset][0] <= ranked[0][0]:
            break
        batch_size = 2 * limit if offset == 0 else 400
        batch = page_candidates[offset:offset + batch_size]
        offset += len(batch)
        valid_ids = _matching_autobiographical_source_event_ids(
            db, user_id, [item for _, item in batch], source_table_exists
        )
        for key, item in batch:
            if item["id"] not in valid_ids:
                continue
            if len(ranked) < limit:
                heapq.heappush(ranked, (key, item))
            elif key > ranked[0][0]:
                heapq.heapreplace(ranked, (key, item))
    return source_table_exists


def search_autobiographical_events(
    db: sqlite3.Connection,
    user_id: str,
    query: str,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Retrieve source-grounded episodes by multi-term relevance.

    Matching remains strictly scoped to user_id. Linked assistant replies are
    included only when a matching user episode has an explicit same-turn link;
    the link is labeled as dialogue context, never as semantic confirmation.
    """
    user_id = _validated_user_id(user_id)
    if not isinstance(query, str):
        raise ValueError("La recherche doit être du texte.")
    query = query.strip()[:200]
    if not query:
        return []
    limit = _bounded_limit(limit, 30)
    normalized_query = _normalize_search_text(query)
    tokens = [
        token for token in normalized_query.split()
        if len(token) >= 2 and token not in _SEARCH_STOPWORDS
    ]
    terms = set(tokens)
    if not terms:
        return []

    # Scan the complete autobiographical history in bounded keyset pages.
    # Keep only the best requested results in memory so recall remains usable
    # for very long-lived users without loading the entire journal at once.
    # Resolve remote table metadata lazily, once only if a page has matches.
    source_table_exists: bool | None = None
    ranked: list[_RankedEpisode] = []
    # Larger bounded pages reduce remote Turso round-trips for long histories.
    # Ranking still considers every episode, including the oldest ones.
    page_size = 2000
    last_seen_id: int | None = None
    while True:
        if last_seen_id is None:
            rows = db.execute(
                """
                SELECT id, source_conversation_id, actor, event_type, content,
                       happened_at, importance
                FROM autobiographical_events
                WHERE user_id=?
                ORDER BY id DESC
                LIMIT ?
                """,
                (user_id, page_size),
            ).fetchall()
        else:
            rows = db.execute(
                """
                SELECT id, source_conversation_id, actor, event_type, content,
                       happened_at, importance
                FROM autobiographical_events
                WHERE user_id=? AND id < ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (user_id, last_seen_id, page_size),
            ).fetchall()
        if not rows:
            break
        page_candidates: list[_RankedEpisode] = []
        for row in rows:
            item = episode_view(row)
            if not _is_valid_autobiographical_event(item):
                continue
            normalized_content = _normalize_search_text(item["content"])
            content_tokens = set(normalized_content.split())
            if not content_tokens:
                continue
            # Match complete normalized tokens only: substring matches can create
            # false autobiographical recalls (e.g. "art" inside "partage").
            matched_tokens = terms & content_tokens
            present = len(matched_tokens)
            if not present:
                continue
            coverage = present / len(terms)
            phrase_bonus = 0.35 if normalized_query and normalized_query in normalized_content else 0.0
            importance = max(1, min(5, int(item.get("importance") or 1)))
            # Relevance dominates importance: an unrelated important episode cannot win.
            score = coverage * 4.0 + phrase_bonus + importance * 0.04
            key = (score, importance, _timestamp_sort_key(item["happened_at"]), item["id"])
            if len(ranked) == limit and key <= ranked[0][0]:
                continue
            item["relevance_score"] = round(score, 4)
            item["matched_terms"] = [
                token for token in dict.fromkeys(tokens) if token in content_tokens
            ]
            item["dialogue_context"] = False
            page_candidates.append((key, item))

        source_table_exists = _merge_verified_page(
            db, user_id, page_candidates, ranked, limit, source_table_exists
        )
        if len(rows) < page_size:
            break
        last_seen_id = int(rows[-1]["id"])

    ranked.sort(reverse=True)
    selected = [item for _, item in ranked]
    # Add the paired Chappie reply for a matching user statement, but only via
    # the explicit same-dialogue-turn relation stored at ingestion time.
    selected_ids = {int(item["id"]) for item in selected}
    # Preserve the response paired with the strongest matching user episode.
    # A full result page must not silently discard dialogue context: reserve a
    # slot by evicting the lowest-ranked *other* episode only when necessary.
    preferred_user_event = next(
        (
            item for item in selected
            if item.get("actor") == "user"
            and isinstance(item.get("id"), int)
            and not isinstance(item.get("id"), bool)
        ),
        None,
    )
    if preferred_user_event is not None and limit > 1:
        source_event_id = int(preferred_user_event["id"])
        linked = db.execute(
            f"""
            SELECT target.id, target.source_conversation_id, target.actor, target.event_type,
                   target.content, target.happened_at, target.importance
            FROM autobiographical_links l
            JOIN autobiographical_events source
              ON source.id=l.source_event_id AND source.user_id=l.user_id
            JOIN autobiographical_events target
              ON target.id=l.target_event_id AND target.user_id=l.user_id
            WHERE l.user_id=? AND l.relation_type='same_dialogue_turn'
              AND l.source_event_id=?
              {_dialogue_filter(bool(source_table_exists))}
            ORDER BY target.id DESC
            LIMIT 1
            """,
            (user_id, source_event_id),
        ).fetchall()
        for row in linked:
            item = episode_view(row)
            if (
                not _is_valid_autobiographical_event(item)
                or not _source_matches_event(db, user_id, item, source_table_exists)
            ):
                continue
            if int(item["id"]) in selected_ids:
                continue
            item["relevance_score"] = 0.0
            item["matched_terms"] = []
            item["dialogue_context"] = True
            if len(selected) >= limit:
                # The preferred source is first among ranked results; never
                # evict it. Keep the highest-ranked context within the bound.
                evict_index = next(
                    (
                        index for index in range(len(selected) - 1, -1, -1)
                        if int(selected[index].get("id") or 0) != source_event_id
                    ),
                    None,
                )
                if evict_index is None:
                    break
                selected.pop(evict_index)
            selected.append(item)
            selected_ids.add(int(item["id"]))
            break
    return selected



def find_related_autobiographical_events(
    db: sqlite3.Connection,
    user_id: str,
    event_id: int,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Suggest past episodes with shared meaningful terms, never assert causality.

    Results are lexical candidates only. A shared word is not proof that two
    episodes concern the same object, person, or cause. No rows are written.
    """
    user_id = _validated_user_id(user_id)
    event_id = _validated_integer(event_id, "Identifiant d’épisode")
    limit = _bounded_limit(limit, 10)
    source = db.execute(
        """
        SELECT id, source_conversation_id, actor, event_type, content,
               happened_at, importance
        FROM autobiographical_events
        WHERE user_id=? AND id=?
        """,
        (user_id, event_id),
    ).fetchone()
    if source is None or not _is_valid_autobiographical_event(dict(source)):
        return []
    source_table_exists = _conversations_table_exists(db)
    if not _source_matches_event(db, user_id, dict(source), source_table_exists):
        return []

    def terms(value: str) -> set[str]:
        return {
            token for token in _normalize_search_text(value).split()
            if len(token) >= 3 and token not in _SEARCH_STOPWORDS
        }

    source_terms = terms(source["content"])
    if len(source_terms) < 2:
        return []

    candidates: list[_RankedEpisode] = []
    # Match the bounded recall page size to avoid excessive Turso round trips
    # while preserving a complete scan of older episodes.
    page_size = 2000
    last_seen_id: int | None = None
    while True:
        if last_seen_id is None:
            rows = db.execute(
                """
                SELECT id, source_conversation_id, actor, event_type, content,
                       happened_at, importance
                FROM autobiographical_events
                WHERE user_id=? AND id<>?
                ORDER BY id DESC
                LIMIT ?
                """,
                (user_id, event_id, page_size),
            ).fetchall()
        else:
            rows = db.execute(
                """
                SELECT id, source_conversation_id, actor, event_type, content,
                       happened_at, importance
                FROM autobiographical_events
                WHERE user_id=? AND id<>? AND id < ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (user_id, event_id, last_seen_id, page_size),
            ).fetchall()
        if not rows:
            break
        page_candidates: list[_RankedEpisode] = []
        for row in rows:
            item = episode_view(row)
            if not _is_valid_autobiographical_event(item):
                continue
            candidate_terms = terms(item["content"])
            common = sorted(source_terms & candidate_terms)
            # Require at least two meaningful shared terms to reduce weak matches.
            if len(common) < 2:
                continue
            union = source_terms | candidate_terms
            score = len(common) / max(1, len(union))
            item["shared_terms"] = common[:12]
            item["lexical_similarity"] = round(score, 4)
            item["relation_status"] = "candidate_only"
            item["interpretation_warning"] = (
                "Chevauchement lexical uniquement : identité, causalité et "
                "équivalence entre expériences non confirmées."
            )
            key = (item["lexical_similarity"], _timestamp_sort_key(item["happened_at"]), item["id"])
            if len(candidates) < limit or key > candidates[0][0]:
                page_candidates.append((key, item))

        _merge_verified_page(db, user_id, page_candidates, candidates, limit, source_table_exists)
        if len(rows) < page_size:
            break
        last_seen_id = int(rows[-1]["id"])

    candidates.sort(reverse=True)
    return [item for _, item in candidates]


def autobiographical_statistics(
    db: sqlite3.Connection,
    user_id: str,
) -> dict[str, int]:
    user_id = _validated_user_id(user_id)
    # Statistics must describe recall-eligible episodes, not merely raw rows.
    # This keeps dashboards honest when legacy/corrupt records are rejected by
    # list and search. Links count only when both endpoints are valid episodes.
    provenance = _source_provenance_filter(db)
    row = db.execute(
        f"""
        WITH valid_events AS (
            SELECT id, user_id, actor, happened_at, source_conversation_id
            FROM autobiographical_events
            WHERE user_id=?
              {provenance}
              AND typeof(id)='integer' AND id > 0
              AND typeof(source_conversation_id)='integer'
              AND source_conversation_id > 0
              AND actor IN ('user', 'assistant')
              AND typeof(event_type)='text' AND length(trim(event_type, {_SQL_STRIP_CHARSET})) > 0
              AND typeof(content)='text' AND length(trim(content, {_SQL_STRIP_CHARSET})) > 0
              AND typeof(happened_at)='text'
              AND julianday(happened_at) IS NOT NULL
              AND typeof(importance)='integer' AND importance BETWEEN 1 AND 5
        )
        SELECT COUNT(*) AS total,
               SUM(CASE WHEN actor='user' THEN 1 ELSE 0 END) AS user_events,
               SUM(CASE WHEN actor='assistant' THEN 1 ELSE 0 END) AS chappie_events,
               (SELECT COUNT(*) FROM autobiographical_links l
                JOIN valid_events source ON source.id=l.source_event_id
                                        AND source.user_id=l.user_id
                JOIN valid_events target ON target.id=l.target_event_id
                                        AND target.user_id=l.user_id
                WHERE l.user_id=? AND l.relation_type='same_dialogue_turn'
                {_dialogue_filter(bool(provenance))}) AS dialogue_links
        FROM valid_events
        """,
        (user_id, user_id),
    ).fetchone()
    return {
        "total_events": int(row["total"] or 0),
        "user_events": int(row["user_events"] or 0),
        "chappie_events": int(row["chappie_events"] or 0),
        "dialogue_links": int(row["dialogue_links"] or 0),
    }
