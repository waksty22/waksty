import sqlite3
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from world.spatial_memory import init_spatial_tables

from cognition.shared_brain import (
    format_shared_brain_context,
    get_shared_brain_snapshot,
    build_spatial_memory_context,
    merge_live_transcript,
)


def make_db():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE personal_vocabulary (
            id INTEGER PRIMARY KEY, user_id TEXT, word TEXT, meaning TEXT,
            state TEXT, exposure_count INTEGER, evidence TEXT,
            created_at TEXT, updated_at TEXT
        );
        CREATE TABLE sensory_observations (
            observation_id TEXT, user_id TEXT, modality TEXT, content TEXT,
            source TEXT, confidence REAL, metadata_json TEXT, created_at TEXT
        );
        CREATE TABLE memories (
            id INTEGER PRIMARY KEY, user_id TEXT, category TEXT, content TEXT,
            importance INTEGER, tags TEXT, access_count INTEGER,
            created_at TEXT, updated_at TEXT
        );
        CREATE TABLE skills (
            id INTEGER PRIMARY KEY, user_id TEXT, skill_name TEXT, level REAL,
            xp REAL, evidence TEXT, updated_at TEXT
        );
        CREATE TABLE emotional_state (
            user_id TEXT, joy REAL, fear REAL, curiosity REAL,
            frustration REAL, sadness REAL, energy REAL, updated_at TEXT
        );
    """)
    return db


class _TransactionCheckingConnection:
    def __init__(self, connection):
        self.connection = connection

    @property
    def in_transaction(self):
        return self.connection.in_transaction

    def execute(self, sql, parameters=()):
        if sql.lstrip().upper().startswith("SELECT"):
            assert self.connection.in_transaction, (
                "every snapshot SELECT must share an explicit read transaction"
            )
        return self.connection.execute(sql, parameters)

    def commit(self):
        return self.connection.commit()

    def rollback(self):
        return self.connection.rollback()



def test_counts_use_shallow_aggregate_query_for_all_cognitive_modules():
    from cognition.shared_brain import TABLES, _counts

    db = make_db()
    special = {
        "spatial_sessions": "session_id TEXT, user_id TEXT, consented INTEGER",
        "spatial_visits": "user_id TEXT, session_id TEXT",
        "place_memories": "user_id TEXT, session_id TEXT",
    }
    existing = {row[0] for row in db.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    )}
    for table, _order_by in TABLES.values():
        if table in existing or table == "memories_v19":
            continue
        columns = special.get(table, "user_id TEXT")
        db.execute(f"CREATE TABLE {table} ({columns})")

    # Populate every module for one user and ensure the aggregate snapshot
    # remains complete while using a single shallow SELECT statement.
    for table, _order_by in TABLES.values():
        if table == "memories_v19":
            continue
        if table == "spatial_sessions":
            db.execute("INSERT INTO spatial_sessions VALUES ('session-1', 'creator', 1)")
        elif table == "spatial_visits":
            db.execute("INSERT INTO spatial_visits (user_id, session_id) VALUES ('creator', 'session-1')")
        elif table == "place_memories":
            db.execute("INSERT INTO place_memories (user_id, session_id) VALUES ('creator', NULL)")
        else:
            db.execute(f"INSERT INTO {table} (user_id) VALUES ('creator')")

    totals = _counts(db, "creator")
    assert set(totals) == set(TABLES)
    assert totals["vocabulary"] == 1  # the populated personal_vocabulary table is counted
    assert totals["spatial_sessions"] == 1
    assert totals["spatial_visits"] == 1
    assert totals["place_memories"] == 1
    db.close()


def test_snapshot_reads_are_consistent_and_caller_transactions_are_preserved():
    db = make_db()
    checked = _TransactionCheckingConnection(db)

    # A standalone snapshot must open and release its own read transaction.
    get_shared_brain_snapshot(checked, "creator")
    assert not db.in_transaction

    # When called inside a caller-owned transaction, the snapshot must not
    # commit or end the caller's transaction.
    db.execute(
        "INSERT INTO personal_vocabulary VALUES "
        "(1,'creator','bonjour','','heard',1,'','t0','t1')"
    )
    assert db.in_transaction
    snapshot = get_shared_brain_snapshot(checked, "creator")
    assert snapshot["vocabulary"][0]["word"] == "bonjour"
    assert db.in_transaction
    db.rollback()
    db.close()


def test_query_prioritizes_older_relevant_vocabulary_over_recent_sample():
    db = make_db()
    db.execute(
        "INSERT INTO personal_vocabulary VALUES "
        "(1,'creator','trésor','objet précieux','understood',3,'validation','t0','2000-01-01')"
    )
    for index in range(12):
        db.execute(
            "INSERT INTO personal_vocabulary VALUES "
            "(?,'creator',?,'','heard',1,'exposition','t0',?)",
            (index + 2, f"motrecent{index}", f"2026-11-{index + 1:02d}"),
        )

    recent_snapshot = get_shared_brain_snapshot(db, "creator", limit=8)
    assert all(row["word"] != "trésor" for row in recent_snapshot["vocabulary"])

    relevant_snapshot = get_shared_brain_snapshot(
        db, "creator", limit=8, query="Parle-moi du tresor"
    )
    assert relevant_snapshot["vocabulary"][0]["word"] == "trésor"
    assert relevant_snapshot["statistics"]["totals"]["vocabulary"] == 13
    db.close()


def test_query_prioritizes_historical_sensory_content_over_recent_observations():
    db = make_db()
    db.execute("""
        CREATE TABLE word_visual_associations (
            id INTEGER PRIMARY KEY, user_id TEXT, word TEXT,
            observation_id TEXT, evidence TEXT, created_at TEXT
        )
    """)
    db.execute(
        "INSERT INTO sensory_observations VALUES "
        "('old-vision','creator','vision','Une tasse rouge avec une anse','camera',0.0,'{}','2000-01-01')"
    )
    for index in range(12):
        db.execute(
            "INSERT INTO sensory_observations VALUES (?,?,?,?,?,?,?,?)",
            (f"recent-{index}", "creator", "vision", f"Observation récente numéro {index}",
             "camera", 0.0, "{}", f"2026-11-{index + 1:02d}"),
        )

    recent = get_shared_brain_snapshot(db, "creator", limit=5)
    assert all(row["observation_id"] != "old-vision" for row in recent["sensory_observations"])

    recalled = get_shared_brain_snapshot(
        db, "creator", limit=5, query="Que sais-tu de la tasse rouge ?"
    )
    assert recalled["sensory_observations"][0]["observation_id"] == "old-vision"
    db.close()


def test_query_retrieves_sensory_content_without_legacy_association_table():
    db = make_db()
    db.execute(
        "INSERT INTO sensory_observations VALUES "
        "('old-vision','creator','vision','Un vélo bleu posé contre le mur','camera',0.0,'{}','2000-01-01')"
    )
    for index in range(8):
        db.execute(
            "INSERT INTO sensory_observations VALUES (?,?,?,?,?,?,?,?)",
            (f"recent-{index}", "creator", "vision", f"Observation récente {index}",
             "camera", 0.0, "{}", f"2026-11-{index + 1:02d}"),
        )
    recalled = get_shared_brain_snapshot(
        db, "creator", limit=5, query="Rappelle le vélo bleu"
    )
    assert recalled["sensory_observations"][0]["observation_id"] == "old-vision"
    db.close()


def test_snapshot_unifies_persisted_modules_without_promoting_observations():
    db = make_db()
    db.execute(
        "INSERT INTO personal_vocabulary VALUES (1,'creator','pomme','fruit','heard',1,'heard once','t0','t1')"
    )
    db.execute(
        "INSERT INTO sensory_observations VALUES ('obs1','creator','vision','forme rouge','camera',0.4,'{}','t1')"
    )
    db.execute(
        "INSERT INTO memories VALUES (1,'creator','general','fait enseigné',4,'[]',0,'t0','t1')"
    )
    snapshot = get_shared_brain_snapshot(db, "creator")
    assert snapshot["vocabulary"][0]["state"] == "heard"
    assert snapshot["sensory_observations"][0]["modality"] == "vision"
    assert snapshot["memories"][0]["content"] == "fait enseigné"
    assert snapshot["rules"]["observed_is_not_understood"] is True
    assert snapshot["statistics"]["totals"]["vocabulary"] == 1
    db.close()


def test_snapshot_surfaces_schema_errors_instead_of_silently_hiding_data():
    db = make_db()
    db.execute("DROP TABLE personal_vocabulary")
    db.execute(
        "CREATE TABLE personal_vocabulary "
        "(user_id TEXT, word TEXT, state TEXT)"
    )

    try:
        get_shared_brain_snapshot(db, "creator")
    except sqlite3.OperationalError as exc:
        assert "no such column" in str(exc).casefold()
    else:
        raise AssertionError("A broken existing table must not look like empty vocabulary")
    db.close()


def test_memories_v19_schema_error_does_not_fall_back_to_legacy_memories():
    db = make_db()
    db.execute(
        "CREATE TABLE memories_v19 (id INTEGER, user_id TEXT, category TEXT, content TEXT)"
    )

    try:
        get_shared_brain_snapshot(db, "creator")
    except sqlite3.OperationalError as exc:
        assert "no such column" in str(exc).casefold()
    else:
        raise AssertionError("A broken V19 memory table must not be hidden by legacy fallback")
    db.close()


def test_snapshot_is_scoped_to_user():
    db = make_db()
    db.execute(
        "INSERT INTO personal_vocabulary VALUES (1,'alice','bonjour','','heard',1,'','t0','t1')"
    )
    snapshot = get_shared_brain_snapshot(db, "bob")
    assert snapshot["vocabulary"] == []
    assert snapshot["statistics"]["totals"]["vocabulary"] == 0
    db.close()


def test_context_format_is_bounded_and_explicit():
    db = make_db()
    snapshot = get_shared_brain_snapshot(db, "creator")
    context = format_shared_brain_context(snapshot)
    assert "V35" in context
    assert "une hypothèse n'est pas un fait" in context
    assert len(context) <= 19000
    db.close()


def test_live_transcript_merges_incremental_chunks():
    assert merge_live_transcript("", "Bonjour") == "Bonjour"
    assert merge_live_transcript("Bonjour", "Bonjour") == "Bonjour"
    assert merge_live_transcript("Bonjour tout", "tout va bien") == "Bonjour tout va bien"
    assert merge_live_transcript("Bonjour", "Bonjour tout le monde") == "Bonjour tout le monde"
    assert merge_live_transcript("Bonjour Chappie", "encore") == "Bonjour Chappie encore"
    assert merge_live_transcript("hello", "lo world") == "hello lo world"


def test_context_budget_never_cuts_json_records_and_reports_omissions():
    from cognition.shared_brain import MAX_CONTEXT_CHARS

    rows = [
        {"id": index, "content": "souvenir " + ("important " * 90)}
        for index in range(120)
    ]
    snapshot = {
        "autobiographical_events": rows,
        "statistics": {"totals": {"autobiographical_events": len(rows)}},
        "rules": {"unknowns_must_remain_unknown": True},
    }
    context = format_shared_brain_context(snapshot)

    assert len(context) <= MAX_CONTEXT_CHARS
    assert "CONTEXTE PARTIEL" in context
    assert "Les données omises restent en base" in context

    match = re.search(
        r"ÉPISODES AUTOBIOGRAPHIQUES SOURCÉS:\n(\[.*?\])",
        context,
        flags=re.S,
    )
    assert match is not None
    decoded = json.loads(match.group(1))
    assert decoded
    assert all(isinstance(item, dict) and "id" in item for item in decoded)
    assert decoded[-1]["id"] < len(rows) - 1


def test_context_keeps_statistics_and_all_records_when_under_budget():
    snapshot = {
        "vocabulary": [{"word": "bonjour", "state": "heard"}],
        "statistics": {"totals": {"vocabulary": 1}},
    }
    context = format_shared_brain_context(snapshot)
    match = re.search(
        r"VOCABULAIRE PERSONNEL — état d'acquisition:\n(\[.*?\])",
        context,
        flags=re.S,
    )
    assert match is not None
    assert json.loads(match.group(1)) == snapshot["vocabulary"]
    assert "STATISTIQUES DES DONNÉES PERSISTÉES" in context
    assert "CONTEXTE PARTIEL" not in context



def test_snapshot_rejects_coerced_limits_and_invalid_user_ids():
    db = make_db()
    for invalid_limit in (True, False, 1.5, "5", None, 0, -1):
        try:
            get_shared_brain_snapshot(db, "creator", limit=invalid_limit)
        except ValueError:
            pass
        else:
            raise AssertionError(f"limit should be rejected: {invalid_limit!r}")

    for invalid_user in ("", "   ", "x" * 81, 123, None):
        try:
            get_shared_brain_snapshot(db, invalid_user)
        except ValueError:
            pass
        else:
            raise AssertionError(f"user_id should be rejected: {invalid_user!r}")

    snapshot = get_shared_brain_snapshot(db, " creator ", limit=2)
    assert snapshot["statistics"]["totals"]["vocabulary"] == 0
    db.close()



def test_shared_brain_excludes_corrupt_legacy_memory_records():
    db = make_db()
    db.execute(
        "INSERT INTO memories VALUES (1,'creator','general','Souvenir valide',3,?,0,'t0','t1')",
        (json.dumps(["ok"]),),
    )
    db.execute(
        "INSERT INTO memories VALUES (2,'creator','general',?,3,'[]',0,'t0','t1')",
        (b"contenu binaire",),
    )
    db.execute(
        "INSERT INTO memories VALUES (3,'creator','general','Tags binaires',3,?,0,'t0','t1')",
        (b"tags binaires",),
    )
    snapshot = get_shared_brain_snapshot(db, "creator")
    assert [row["content"] for row in snapshot["memories"]] == ["Souvenir valide"]
    assert snapshot["memories"][0]["tags"] == ["ok"]
    db.close()



def test_shared_brain_rejects_unknown_memory_provenance():
    db = make_db()
    db.execute(
        "INSERT INTO memories VALUES (1,'creator','general','Souvenir sans provenance fiable',3,?,0,'t0','t1')",
        (json.dumps([]),),
    )
    # Add the newer provenance column to simulate the V19 schema.
    db.execute("ALTER TABLE memories ADD COLUMN source_type TEXT")
    db.execute("UPDATE memories SET source_type='fabricated'")
    db.execute(
        "INSERT INTO memories VALUES (2,'creator','general','Provenance binaire',3,?,0,'t0','t1',?)",
        (json.dumps([]), b"taught"),
    )
    snapshot = get_shared_brain_snapshot(db, "creator")
    assert snapshot["memories"] == []
    db.close()



def test_live_transcript_ignores_repeated_shorter_prefix_chunks():
    assert merge_live_transcript(
        "Bonjour tout le monde", "Bonjour tout"
    ) == "Bonjour tout le monde"
    assert merge_live_transcript(
        "Bonjour tout le monde", "bonjour TOUT"
    ) == "Bonjour tout le monde"

def test_live_transcript_rejects_non_text_chunks_without_stringifying_them():
    for invalid in (None, 123, 1.5, True, b"Bonjour", {"text": "Bonjour"}, ["Bonjour"]):
        assert merge_live_transcript("Bonjour", invalid) == "Bonjour"
        assert merge_live_transcript(invalid, "salut") == "salut"


def test_snapshot_includes_validated_word_links_and_unconfirmed_perception_candidates():
    db = make_db()
    db.executescript("""
        CREATE TABLE word_visual_associations (
            id INTEGER PRIMARY KEY, user_id TEXT, word TEXT,
            observation_id TEXT, evidence TEXT, created_at TEXT
        );
        CREATE TABLE perception_fusion_candidates (
            id INTEGER PRIMARY KEY, user_id TEXT,
            audio_observation_id TEXT, vision_observation_id TEXT,
            time_delta_seconds REAL, status TEXT, evidence_json TEXT,
            created_at TEXT
        );
    """)
    db.execute(
        "INSERT INTO word_visual_associations VALUES (1,'creator','pomme','vision-1','validation explicite','t2')"
    )
    db.execute(
        "INSERT INTO perception_fusion_candidates VALUES (1,'creator','audio-1','vision-1',1.2,'candidate',?, 't3')",
        (json.dumps({"rule": "temporal_cooccurrence_only"}),),
    )

    snapshot = get_shared_brain_snapshot(db, "creator")
    assert snapshot["word_visual_associations"][0]["word"] == "pomme"
    assert snapshot["perception_fusions"][0]["status"] == "candidate"
    assert snapshot["perception_fusions"][0]["evidence"]["rule"] == "temporal_cooccurrence_only"

    context = format_shared_brain_context(snapshot)
    assert "ASSOCIATIONS MOT-IMAGE" in context
    assert "RAPPROCHEMENTS AUDIO/VISION" in context
    assert "coïncidences temporelles, non confirmées" in context
    db.close()



def test_shared_brain_context_skips_non_finite_json_records():
    snapshot = {
        "autobiographical_events": [
            {"id": 1, "content": "souvenir valide"},
            {"id": 2, "content": "valeur corrompue", "confidence": float("nan")},
            {"id": 3, "content": "autre souvenir valide"},
        ],
        "statistics": {"totals": {"autobiographical_events": 3}},
    }
    context = format_shared_brain_context(snapshot)
    match = re.search(
        r"ÉPISODES AUTOBIOGRAPHIQUES SOURCÉS:\n(\[.*?\])",
        context,
        flags=re.S,
    )
    assert match is not None
    records = json.loads(match.group(1))
    assert [row["id"] for row in records] == [1, 3]
    assert "CONTEXTE PARTIEL" in context
    assert "NaN" not in match.group(1)

def test_query_retrieves_old_world_model_and_fusion_evidence_with_accent_folding():
    db = make_db()
    db.executescript("""
        CREATE TABLE world_entities (
            id TEXT PRIMARY KEY, user_id TEXT, entity_type TEXT,
            properties_json TEXT, source_type TEXT, confidence REAL,
            last_observed_at TEXT
        );
        CREATE TABLE world_relations (
            id INTEGER PRIMARY KEY, user_id TEXT, subject_id TEXT,
            predicate TEXT, object_id TEXT, source_type TEXT,
            confidence REAL, updated_at TEXT
        );
        CREATE TABLE perception_fusion_candidates (
            id INTEGER PRIMARY KEY, user_id TEXT, audio_observation_id TEXT,
            vision_observation_id TEXT, time_delta_seconds REAL, status TEXT,
            evidence_json TEXT, created_at TEXT
        );
    """)
    db.execute(
        "INSERT INTO world_entities VALUES "
        "('elephant-old','creator','object','{\"label\":\"Éléphant\"}',"
        "'confirmed',1.0,'2000-01-01')"
    )
    db.execute(
        "INSERT INTO world_entities VALUES "
        "('elephant-other-user','alice','object','{\"label\":\"Éléphant\"}',"
        "'confirmed',1.0,'2099-01-01')"
    )
    db.execute(
        "INSERT INTO world_relations VALUES "
        "(1,'creator','elephant-old','confirmed_by_vision','obs-old',"
        "'confirmed',1.0,'2000-01-01')"
    )
    db.execute(
        "INSERT INTO perception_fusion_candidates VALUES "
        "(1,'creator','audio-old','vision-old',0.2,'confirmed',"
        "'{\"human_review\":{\"evidence\":\"Le Créateur confirme l’Éléphant\"}}',"
        "'2000-01-01')"
    )
    for index in range(12):
        entity_id = f"recent-{index}"
        db.execute(
            "INSERT INTO world_entities VALUES (?,?,?,?,?,?,?)",
            (entity_id, "creator", "object", '{"label":"objet récent"}',
             "observed", 0.2, f"2099-01-{index + 1:02d}"),
        )
        db.execute(
            "INSERT INTO world_relations VALUES (?,?,?,?,?,?,?,?)",
            (index + 2, "creator", entity_id, "near", f"place-{index}",
             "observed", 0.2, f"2099-01-{index + 1:02d}"),
        )
        db.execute(
            "INSERT INTO perception_fusion_candidates VALUES "
            "(?,?,?,?,?,?,?,?)",
            (index + 2, "creator", f"audio-{index}", f"vision-{index}",
             0.1, "candidate", '{"audio_excerpt":"bruit sans rapport"}',
             f"2099-01-{index + 1:02d}"),
        )

    snapshot = get_shared_brain_snapshot(db, "creator", limit=8, query="Parle-moi de l'elephant")
    assert snapshot["world_entities"][0]["id"] == "elephant-old"
    assert snapshot["world_relations"][0]["id"] == 1
    assert snapshot["perception_fusions"][0]["id"] == 1
    assert all(row["id"] != "elephant-other-user" for row in snapshot["world_entities"])
    assert len(snapshot["world_entities"]) <= 8
    assert len(snapshot["world_relations"]) <= 8
    assert len(snapshot["perception_fusions"]) <= 8
    db.close()

def test_query_terms_split_french_elisions_and_normalize_accents():
    from cognition.shared_brain import _query_terms

    terms = _query_terms("Parle-moi de l'Éléphant")
    assert "elephant" in terms
    assert "l'elephant" not in terms


def test_query_prioritizes_older_relevant_spatial_places_and_linked_gps_samples():
    db = make_db()
    db.executescript("""
        CREATE TABLE spatial_sessions (
            session_id TEXT PRIMARY KEY, user_id TEXT, device_label TEXT,
            consented INTEGER, started_at TEXT, ended_at TEXT, created_at TEXT
        );
        CREATE TABLE spatial_visits (
            id INTEGER PRIMARY KEY, user_id TEXT, session_id TEXT,
            latitude REAL, longitude REAL, accuracy_m REAL, altitude_m REAL,
            heading_deg REAL, speed_mps REAL, recorded_at TEXT, source TEXT,
            created_at TEXT
        );
        CREATE TABLE place_memories (
            place_id TEXT PRIMARY KEY, user_id TEXT, label TEXT, description TEXT,
            visual_signature TEXT, session_id TEXT, latitude REAL, longitude REAL,
            confidence REAL, identity_status TEXT, candidate_place_id TEXT,
            similarity_score REAL, confirmation_evidence TEXT, confirmed_at TEXT,
            first_seen_at TEXT, last_seen_at TEXT, observations_count INTEGER,
            created_at TEXT, updated_at TEXT
        );
    """)
    db.execute(
        "INSERT INTO spatial_sessions VALUES "
        "('old-session','creator','phone',1,'2000-01-01',NULL,'2000-01-01')"
    )
    db.execute(
        "INSERT INTO place_memories VALUES "
        "('old-place','creator','Mairie','Grand bâtiment en pierre près de la place',"
        "'mairie pierre tour','old-session',48.1,-2.8,0.6,'confirmed',NULL,0.9,"
        "'Nom vérifié par le créateur','2000-01-02','2000-01-01','2000-01-02',2,"
        "'2000-01-01','2000-01-02')"
    )
    db.execute(
        "INSERT INTO spatial_visits VALUES "
        "(1,'creator','old-session',48.1,-2.8,10,NULL,NULL,NULL,'2000-01-02',"
        "'browser_geolocation','2000-01-02')"
    )
    for index in range(12):
        sid = f"recent-session-{index}"
        db.execute(
            "INSERT INTO spatial_sessions VALUES (?,?,?,1,?,NULL,?)",
            (sid, "creator", "phone", f"2026-11-{index+1:02d}", f"2026-11-{index+1:02d}"),
        )
        db.execute(
            "INSERT INTO place_memories VALUES (?,?,?,?,?,?,NULL,NULL,0.2,"
            "'unconfirmed',NULL,0.0,'',NULL,?,?,1,?,?)",
            (f"recent-place-{index}", "creator", "Lieu récent",
             f"Description sans rapport {index}", "lieu récent",
             sid, f"2026-11-{index+1:02d}", f"2026-11-{index+1:02d}",
             f"2026-11-{index+1:02d}", f"2026-11-{index+1:02d}"),
        )
        db.execute(
            "INSERT INTO spatial_visits VALUES (?,?,?,?,?,10,NULL,NULL,NULL,?,?,?)",
            (index+2, "creator", sid, 47.0, -2.0,
             f"2026-11-{index+1:02d}", "browser_geolocation",
             f"2026-11-{index+1:02d}"),
        )

    recent = get_shared_brain_snapshot(db, "creator", limit=8)
    assert all(row["place_id"] != "old-place" for row in recent["place_memories"])

    relevant = get_shared_brain_snapshot(
        db, "creator", limit=8, query="où se trouve la mairie en pierre"
    )
    assert relevant["place_memories"][0]["place_id"] == "old-place"
    assert relevant["spatial_sessions"][0]["session_id"] == "old-session"
    assert relevant["spatial_visits"][0]["session_id"] == "old-session"
    assert relevant["statistics"]["totals"]["place_memories"] == 13
    assert all(row["user_id"] == "creator" for row in relevant["place_memories"])
    db.close()


def test_query_prioritizes_older_autobiographical_experiences_for_live_shared_context():
    db = make_db()
    db.executescript("""
        CREATE TABLE autobiographical_events (
            id INTEGER PRIMARY KEY, user_id TEXT, source_conversation_id INTEGER,
            actor TEXT, event_type TEXT, content TEXT, happened_at TEXT,
            importance INTEGER, created_at TEXT
        );
    """)
    db.execute(
        "INSERT INTO autobiographical_events VALUES "
        "(1,'creator',1,'user','user_statement',"
        "'J ai appris a reconnaître la mairie en pierre près du vieux pont',"
        "'2000-01-01',4,'2000-01-01')"
    )
    for index in range(12):
        db.execute(
            "INSERT INTO autobiographical_events VALUES (?,?,?,?,?,?,?,?,?)",
            (index + 2, "creator", index + 2, "user", "user_statement",
             f"Conversation récente sans rapport numéro {index}",
             f"2026-11-{index+1:02d}", 2, f"2026-11-{index+1:02d}"),
        )
    db.execute(
        "INSERT INTO autobiographical_events VALUES "
        "(99,'other-user',99,'user','user_statement','mairie en pierre',"
        "'2099-01-01',5,'2099-01-01')"
    )

    recent = get_shared_brain_snapshot(db, "creator", limit=8)
    assert all(row["id"] != 1 for row in recent["autobiographical_events"])

    relevant = get_shared_brain_snapshot(
        db, "creator", limit=8, query="où se trouve la mairie en pierre"
    )
    assert relevant["autobiographical_events"][0]["id"] == 1
    assert all(row["user_id"] == "creator" for row in relevant["autobiographical_events"])
    assert relevant["statistics"]["totals"]["autobiographical_events"] == 13
    db.close()



def test_shared_brain_excludes_spatial_records_without_explicit_consent():
    db = make_db()
    db.executescript("""
        CREATE TABLE spatial_sessions (
            session_id TEXT PRIMARY KEY, user_id TEXT, device_label TEXT,
            consented INTEGER, started_at TEXT, ended_at TEXT, created_at TEXT
        );
        CREATE TABLE spatial_visits (
            id INTEGER PRIMARY KEY, user_id TEXT, session_id TEXT,
            latitude REAL, longitude REAL, accuracy_m REAL, altitude_m REAL,
            heading_deg REAL, speed_mps REAL, recorded_at TEXT, source TEXT,
            created_at TEXT
        );
        CREATE TABLE place_memories (
            place_id TEXT PRIMARY KEY, user_id TEXT, label TEXT, description TEXT,
            visual_signature TEXT, session_id TEXT, latitude REAL, longitude REAL,
            confidence REAL, identity_status TEXT, candidate_place_id TEXT,
            similarity_score REAL, confirmation_evidence TEXT, confirmed_at TEXT,
            first_seen_at TEXT, last_seen_at TEXT, observations_count INTEGER,
            created_at TEXT, updated_at TEXT
        );
    """)
    db.executemany(
        "INSERT INTO spatial_sessions VALUES (?,?,?,?,?,?,?)",
        [
            ("allowed", "creator", "phone", 1, "2026-01-01", None, "2026-01-01"),
            ("denied", "creator", "phone", 0, "2026-01-02", None, "2026-01-02"),
            ("other-user", "alice", "phone", 1, "2026-01-03", None, "2026-01-03"),
        ],
    )
    db.executemany(
        "INSERT INTO place_memories VALUES (?,?,?,?,?,?,NULL,NULL,0.5,'unconfirmed',NULL,0.0,'',NULL,?,?,1,?,?)",
        [
            ("place-allowed", "creator", "Mairie", "Lieu autorisé", "mairie", "allowed",
             "2026-01-01", "2026-01-01", "2026-01-01", "2026-01-01"),
            ("place-denied", "creator", "Maison privée", "Lieu sans consentement", "maison", "denied",
             "2026-01-02", "2026-01-02", "2026-01-02", "2026-01-02"),
            ("place-other-user", "alice", "Mairie", "Autre utilisateur", "mairie", "other-user",
             "2026-01-03", "2026-01-03", "2026-01-03", "2026-01-03"),
        ],
    )
    db.executemany(
        "INSERT INTO spatial_visits VALUES (?,?,?,?,?,10,NULL,NULL,NULL,?,?,?)",
        [
            (1, "creator", "allowed", 48.1, -2.8, "2026-01-01", "browser_geolocation", "2026-01-01"),
            (2, "creator", "denied", 48.2, -2.9, "2026-01-02", "browser_geolocation", "2026-01-02"),
        ],
    )

    snapshot = get_shared_brain_snapshot(db, "creator", limit=20, query="mairie maison privée")
    assert [row["session_id"] for row in snapshot["spatial_sessions"]] == ["allowed"]
    assert [row["id"] for row in snapshot["spatial_visits"]] == [1]
    assert [row["place_id"] for row in snapshot["place_memories"]] == ["place-allowed"]
    assert snapshot["statistics"]["totals"]["spatial_sessions"] == 1
    assert snapshot["statistics"]["totals"]["spatial_visits"] == 1
    assert snapshot["statistics"]["totals"]["place_memories"] == 1
    db.close()


def test_shared_brain_fails_closed_when_spatial_consent_ledger_is_missing():
    db = make_db()
    db.executescript("""
        CREATE TABLE spatial_visits (
            id INTEGER PRIMARY KEY, user_id TEXT, session_id TEXT,
            latitude REAL, longitude REAL, accuracy_m REAL, altitude_m REAL,
            heading_deg REAL, speed_mps REAL, recorded_at TEXT, source TEXT,
            created_at TEXT
        );
        CREATE TABLE place_memories (
            place_id TEXT PRIMARY KEY, user_id TEXT, label TEXT, description TEXT,
            visual_signature TEXT, session_id TEXT, latitude REAL, longitude REAL,
            confidence REAL, identity_status TEXT, candidate_place_id TEXT,
            similarity_score REAL, confirmation_evidence TEXT, confirmed_at TEXT,
            first_seen_at TEXT, last_seen_at TEXT, observations_count INTEGER,
            created_at TEXT, updated_at TEXT
        );
        INSERT INTO spatial_visits VALUES
            (1, 'creator', 'unknown-consent', 48.1, -2.8, 10, NULL, NULL, NULL,
             '2026-01-01', 'browser_geolocation', '2026-01-01');
        INSERT INTO place_memories VALUES
            ('place-unknown-consent', 'creator', 'Lieu', 'Sans registre de consentement',
             'lieu', 'unknown-consent', NULL, NULL, 0.5, 'unconfirmed', NULL, 0.0,
             '', NULL, '2026-01-01', '2026-01-01', 1, '2026-01-01', '2026-01-01');
    """)

    snapshot = get_shared_brain_snapshot(db, "creator", limit=20, query="lieu")
    assert snapshot["spatial_sessions"] == []
    assert snapshot["spatial_visits"] == []
    assert snapshot["place_memories"] == []
    assert snapshot["statistics"]["totals"]["spatial_sessions"] == 0
    assert snapshot["statistics"]["totals"]["spatial_visits"] == 0
    assert snapshot["statistics"]["totals"]["place_memories"] == 0
    db.close()


def test_spatial_memory_context_is_query_aware_consent_filtered_and_minimal():
    db = make_db()
    init_spatial_tables(db)
    db.executemany(
        """INSERT INTO spatial_sessions
           (session_id,user_id,device_label,consented,started_at,created_at)
           VALUES (?,?,?,?,?,?)""",
        [
            ("allowed", "creator", "phone", 1, "2026-11-20", "2026-11-20"),
            ("denied", "creator", "phone", 0, "2026-11-21", "2026-11-21"),
        ],
    )
    for place_id, session_id, label in (
        ("p1", "allowed", "Musée de Paris"),
        ("p2", "denied", "Appartement privé Paris"),
    ):
        db.execute(
            """INSERT INTO place_memories
               (place_id,user_id,label,description,visual_signature,session_id,
                latitude,longitude,confidence,identity_status,first_seen_at,
                last_seen_at,created_at,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (place_id, "creator", label, "Façade observée", "pierre paris",
             session_id, 48.85, 2.35, 0.7, "candidate", "2026-11-20",
             "2026-11-20", "2026-11-20", "2026-11-20"),
        )
    context = build_spatial_memory_context(db, "creator", "Parle du musée à Paris")
    payload = json.loads(context)
    assert payload["consent_required"] is True
    assert [row["place_id"] for row in payload["place_memories"]] == ["p1"]
    assert "Appartement privé" not in context
    assert "latitude" not in context and "longitude" not in context
    db.close()


def test_spatial_memory_context_fails_closed_without_consent_ledger():
    db = make_db()
    db.execute(
        """CREATE TABLE place_memories (
            place_id TEXT PRIMARY KEY, user_id TEXT, label TEXT,
            description TEXT, visual_signature TEXT, session_id TEXT,
            confidence REAL, identity_status TEXT, confirmation_evidence TEXT,
            confirmed_at TEXT, first_seen_at TEXT, last_seen_at TEXT,
            observations_count INTEGER, created_at TEXT, updated_at TEXT
        )"""
    )
    db.execute(
        """INSERT INTO place_memories
           (place_id,user_id,label,description,visual_signature,session_id,
            confidence,identity_status,first_seen_at,last_seen_at,created_at,updated_at)
           VALUES ('p1','creator','Paris','Lieu','pierre',NULL,0.5,
                   'candidate','t0','t1','t0','t1')"""
    )
    assert build_spatial_memory_context(db, "creator", "Paris") == ""
    db.close()



def test_live_shared_brain_tool_reads_latest_persisted_snapshot_each_call(monkeypatch):
    from contextlib import nullcontext
    import server

    db = make_db()
    monkeypatch.setattr(server, "db_connection", lambda: nullcontext(db))

    db.execute(
        "INSERT INTO personal_vocabulary VALUES "
        "(1,'creator','bonjour','','heard',1,'audio','t0','t1')"
    )
    first = server.execute_tool("get_shared_brain_state", {}, "creator")
    assert [item["word"] for item in first["vocabulary"]] == ["bonjour"]

    # A new learning event is committed while the same Live session remains open.
    db.execute(
        "INSERT INTO personal_vocabulary VALUES "
        "(2,'creator','merci','','heard',1,'audio','t1','t2')"
    )
    db.commit()

    second = server.execute_tool("get_shared_brain_state", {}, "creator")
    assert {item["word"] for item in second["vocabulary"]} == {"bonjour", "merci"}
    assert second["statistics"]["totals"]["vocabulary"] == 2
    db.close()


def test_live_system_policy_requires_refresh_before_relying_on_session_snapshot():
    import server

    policy = server.IDENTITY_SYSTEM_INSTRUCTION.casefold()
    assert "instantané qui peut devenir obsolète" in policy
    assert "appelle l'outil get_shared_brain_state avant de répondre" in policy
    assert "n'affirme jamais un apprentissage absent de cet état" in policy
    declarations = server.TOOLS[0]["functionDeclarations"]
    refresh_tool = next(
        tool for tool in declarations
        if tool.get("name") == "get_shared_brain_state"
    )
    assert "OBLIGATOIRE avant toute réponse" in refresh_tool["description"]


def test_snapshot_orders_timezone_aware_sensory_observations_by_instant():
    db = make_db()
    db.executemany(
        "INSERT INTO sensory_observations VALUES (?,?,?,?,?,?,?,?)",
        [
            ("earlier", "creator", "vision", "Observation plus ancienne", "camera", 0.9, "{}", "2026-11-26T09:00:00.100+02:00"),
            ("later", "creator", "vision", "Observation plus récente", "camera", 0.9, "{}", "2026-11-26T07:00:00.900Z"),
        ],
    )

    snapshot = get_shared_brain_snapshot(db, "creator")

    assert [row["observation_id"] for row in snapshot["sensory_observations"]] == ["later", "earlier"]
    db.close()


def test_autobiographical_recall_prefers_full_query_coverage_over_importance():
    db = make_db()
    db.execute("""
        CREATE TABLE autobiographical_events (
            id INTEGER PRIMARY KEY,
            user_id TEXT NOT NULL,
            event_type TEXT NOT NULL,
            content TEXT NOT NULL,
            happened_at TEXT NOT NULL,
            importance INTEGER NOT NULL
        )
    """)
    db.executemany(
        "INSERT INTO autobiographical_events VALUES (?, ?, ?, ?, ?, ?)",
        [
            (1, "creator", "conversation", "J'ai parlé d'une tasse", "2026-11-27", 5),
            (2, "creator", "conversation", "La tasse rouge était sur la table", "2020-01-01", 2),
            (3, "creator", "conversation", "Un vélo rouge", "2026-11-26", 4),
        ],
    )

    snapshot = get_shared_brain_snapshot(
        db, "creator", limit=3, query="Rappelle-moi la tasse rouge"
    )

    assert snapshot["autobiographical_events"][0]["id"] == 2
    assert snapshot["autobiographical_events"][1]["id"] == 1
    db.close()


def test_linked_object_experience_reaches_query_context_without_cross_user_leakage():
    db = make_db()
    db.executescript("""
        CREATE TABLE autobiographical_events (
            id INTEGER PRIMARY KEY,
            user_id TEXT NOT NULL,
            source_conversation_id INTEGER,
            actor TEXT NOT NULL,
            event_type TEXT NOT NULL,
            content TEXT NOT NULL,
            happened_at TEXT NOT NULL,
            importance INTEGER NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE object_experiences (
            id INTEGER PRIMARY KEY,
            user_id TEXT NOT NULL,
            object_id TEXT NOT NULL,
            action TEXT NOT NULL,
            outcome TEXT NOT NULL,
            evidence TEXT NOT NULL,
            source_type TEXT NOT NULL,
            confidence REAL NOT NULL,
            created_at TEXT NOT NULL,
            autobiographical_event_id INTEGER
        );
    """)
    db.executemany(
        "INSERT INTO autobiographical_events VALUES (?,?,?,?,?,?,?,?,?)",
        [
            (11, "creator", 101, "user", "user_statement",
             "J'ai poussé la pomme rouge et elle a roulé sous la table.",
             "2026-11-27T14:00:00Z", 4, "2026-11-27T14:00:00Z"),
            (22, "other-user", 202, "user", "user_statement",
             "J'ai poussé la pomme rouge et elle a roulé sous la table.",
             "2026-11-27T14:01:00Z", 4, "2026-11-27T14:01:00Z"),
        ],
    )
    db.executemany(
        "INSERT INTO object_experiences VALUES (?,?,?,?,?,?,?,?,?,?)",
        [
            (1, "creator", "pomme", "j'ai déplacé l'objet",
             "il a bougé", "expérience enregistrée", "taught", 0.9,
             "2026-11-27T14:00:01Z", 11),
            (2, "other-user", "pomme", "j'ai déplacé l'objet",
             "il a bougé", "expérience enregistrée", "taught", 0.9,
             "2026-11-27T14:01:01Z", 22),
        ],
    )

    snapshot = get_shared_brain_snapshot(
        db, "creator", limit=8, query="Rappelle-moi la pomme rouge"
    )

    assert [row["id"] for row in snapshot["object_experiences"]] == [1]
    assert snapshot["object_experiences"][0]["autobiographical_event_id"] == 11
    assert [row["id"] for row in snapshot["autobiographical_events"]] == [11]
    context = format_shared_brain_context(snapshot)
    assert "EXPÉRIENCES D'OBJETS" in context
    assert '"autobiographical_event_id": 11' in context
    assert "J'ai poussé la pomme rouge" in context
    assert "other-user" not in context
    db.close()

def test_metacognitive_reviews_reach_shared_chat_live_context_without_cross_user_leakage():
    db = make_db()
    db.execute("""
        CREATE TABLE metacognition_logs (
            id INTEGER PRIMARY KEY,
            user_id TEXT NOT NULL,
            audit_type TEXT NOT NULL,
            confidence_average REAL NOT NULL,
            confidence_trend TEXT NOT NULL,
            doubt_count INTEGER NOT NULL,
            trace_count INTEGER NOT NULL,
            findings TEXT NOT NULL,
            recommendations TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)
    db.executemany(
        """INSERT INTO metacognition_logs
           (id,user_id,audit_type,confidence_average,confidence_trend,
            doubt_count,trace_count,findings,recommendations,created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        [
            (1, "creator", "general", 0.4, "stable", 2, 4,
             '{"reasoning_quality_verified":false,"confidence_sample_count":4}',
             '["Vérifier les informations avant décision"]', "2026-11-27"),
            (2, "creator", "general", 0.3, "decreasing", 3, 8,
             '{"reasoning_quality_verified":false,"confidence_sample_count":8}',
             '["Examiner les causes de baisse de confiance"]', "2026-11-28"),
            (3, "other-user", "general", 0.99, "increasing", 0, 100,
             '{"reasoning_quality_verified":true}',
             '["Contenu privé autre utilisateur"]', "2026-11-28"),
        ],
    )

    snapshot = get_shared_brain_snapshot(db, "creator", limit=5)
    reviews = snapshot["metacognitive_reviews"]

    assert [row["id"] for row in reviews] == [2, 1]
    assert reviews[0]["findings"]["reasoning_quality_verified"] is False
    assert reviews[0]["recommendations"] == [
        "Examiner les causes de baisse de confiance"
    ]
    assert snapshot["statistics"]["totals"]["metacognitive_reviews"] == 2

    context = format_shared_brain_context(snapshot)
    assert "AUTO-ÉVALUATIONS" in context
    assert "recommandations hypothétiques" in context
    assert "reasoning_quality_verified" in context
    assert "Examiner les causes de baisse de confiance" in context
    assert "Contenu privé autre utilisateur" not in context
    assert "other-user" not in context
    db.close()

def test_snapshot_version_tracks_metacognitive_review_context():
    db = make_db()
    db.execute("""
        CREATE TABLE metacognition_logs (
            id INTEGER PRIMARY KEY,
            user_id TEXT NOT NULL,
            audit_type TEXT NOT NULL,
            confidence_average REAL NOT NULL,
            confidence_trend TEXT NOT NULL,
            doubt_count INTEGER NOT NULL,
            trace_count INTEGER NOT NULL,
            findings TEXT NOT NULL,
            recommendations TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)
    snapshot = get_shared_brain_snapshot(db, "creator")
    assert snapshot["snapshot_version"] == "35.0"
    assert "metacognitive_reviews" in snapshot
    db.close()



class _NoNestedAccentSqlConnection(_TransactionCheckingConnection):
    def execute(self, sql, parameters=()):
        assert "REPLACE(" not in sql.upper(), (
            "query-aware retrieval must not generate deeply nested accent SQL"
        )
        return super().execute(sql, parameters)


def test_query_accent_matching_uses_shallow_glob_patterns_for_hrana_compatibility():
    from cognition.shared_brain import _accent_glob_pattern

    db = sqlite3.connect(":memory:")
    assert db.execute(
        "SELECT LOWER(?) GLOB ?",
        ("Éléphant", _accent_glob_pattern("elephant")),
    ).fetchone()[0] == 1
    assert db.execute(
        "SELECT LOWER(?) GLOB ?",
        ("TRÉSOR", _accent_glob_pattern("tresor", substring=False)),
    ).fetchone()[0] == 1
    assert db.execute(
        "SELECT LOWER(?) GLOB ?",
        ("Un château ancien", _accent_glob_pattern("chateau")),
    ).fetchone()[0] == 1
    assert db.execute(
        "SELECT LOWER(?) GLOB ?",
        ("un éléphant", _accent_glob_pattern("elephant", substring=False)),
    ).fetchone()[0] == 0
    db.close()


def test_query_aware_snapshot_avoids_nested_replacements_and_keeps_accent_recall():
    db = make_db()
    db.execute(
        "INSERT INTO personal_vocabulary VALUES "
        "(1,'creator','trésor','objet précieux','understood',3,'validation','t0','2000-01-01')"
    )

    snapshot = get_shared_brain_snapshot(
        _NoNestedAccentSqlConnection(db),
        "creator",
        limit=8,
        query="Parle-moi du tresor",
    )

    assert snapshot["vocabulary"][0]["word"] == "trésor"
    db.close()


def test_query_accent_ranking_covers_all_generic_cognitive_record_families():
    db = make_db()
    searchable_fields = {
        "object_properties": ("object_id", "property_key", "property_value", "evidence"),
        "causal_observations": ("event", "context", "outcome", "evidence"),
        "causal_hypotheses": ("statement", "predicted_effect", "status"),
        "causal_experiments": ("procedure", "prediction", "result", "evaluation", "status"),
        "imitation_examples": ("behavior", "context", "evidence", "status"),
        "imitation_attempts": ("result", "evidence"),
        "decision_journal": (
            "question", "chosen_option", "reasons", "outcome",
            "options_json", "evidence_json",
        ),
        "preference_evidence": ("domain", "preference", "evidence", "basis"),
        "skills": ("skill_name", "evidence"),
        "competency_tests": ("test_name", "details"),
        "affective_history": ("source", "event_label", "state_json"),
    }
    ordering_columns = {
        "object_properties": ("updated_at",),
        "skills": ("updated_at",),
        "competency_tests": ("tested_at",),
    }

    for table, fields in searchable_fields.items():
        if table != "skills":
            columns = ["id INTEGER", "user_id TEXT"]
            columns.extend(f"{field} TEXT" for field in fields)
            columns.extend(
                f"{field} TEXT" for field in ordering_columns.get(table, ())
            )
            db.execute(f"CREATE TABLE {table} ({', '.join(columns)})")

        columns = ["id", "user_id", *fields, *ordering_columns.get(table, ())]
        for row_id, user_id, searchable_value in (
            (1, "creator", "Un vélo rouge"),
            (2, "creator", "Cuisine ancienne"),
            (3, "other-user", "Un vélo rouge"),
        ):
            values = [row_id, user_id]
            values.extend(
                searchable_value if index == 0 else None
                for index, _field in enumerate(fields)
            )
            if table in {"object_properties", "skills"}:
                values.append("2000-01-01" if row_id == 1 else "2026-11-30")
            elif table == "competency_tests":
                values.append("2000-01-01" if row_id == 1 else "2026-11-30")
            placeholders = ",".join("?" for _ in columns)
            db.execute(
                f"INSERT INTO {table} ({','.join(columns)}) VALUES ({placeholders})",
                values,
            )

    snapshot = get_shared_brain_snapshot(
        db, "creator", limit=8, query="Parle-moi du velo rouge"
    )

    for table in searchable_fields:
        assert snapshot[table][0]["id"] == 1, (
            f"{table} must rank the older accent-matching record ahead "
            "of the newer or higher-ID unrelated record"
        )
        assert all(row["user_id"] == "creator" for row in snapshot[table])

    db.close()


def test_query_ranking_checks_every_searchable_field_in_generic_cognitive_tables():
    db = make_db()
    searchable_fields = {
        "object_properties": ("object_id", "property_key", "property_value", "evidence"),
        "causal_observations": ("event", "context", "outcome", "evidence"),
        "causal_hypotheses": ("statement", "predicted_effect", "status"),
        "causal_experiments": ("procedure", "prediction", "result", "evaluation", "status"),
        "imitation_examples": ("behavior", "context", "evidence", "status"),
        "imitation_attempts": ("result", "evidence"),
        "decision_journal": (
            "question", "chosen_option", "reasons", "outcome",
            "options_json", "evidence_json",
        ),
        "preference_evidence": ("domain", "preference", "evidence", "basis"),
        "skills": ("skill_name", "evidence"),
        "competency_tests": ("test_name", "details"),
        "affective_history": ("source", "event_label", "state_json"),
    }
    timestamp_columns = {
        "object_properties": "updated_at",
        "skills": "updated_at",
        "competency_tests": "tested_at",
    }

    expected_ids = {}
    unrelated_ids = {}
    for table, fields in searchable_fields.items():
        if table != "skills":
            columns = ["id INTEGER", "user_id TEXT"]
            columns.extend(f"{field} TEXT" for field in fields)
            timestamp = timestamp_columns.get(table)
            if timestamp:
                columns.append(f"{timestamp} TEXT")
            db.execute(f"CREATE TABLE {table} ({', '.join(columns)})")

        inserted_expected = []
        inserted_unrelated = []
        for index, field in enumerate(fields, start=1):
            for row_id, value, target in (
                (index, "Un vélo rouge", True),
                (100 + index, "Un paysage calme", False),
            ):
                values = [row_id, "creator"]
                values.extend(
                    value if column == field else None for column in fields
                )
                timestamp = timestamp_columns.get(table)
                if timestamp:
                    values.append(
                        "2000-01-01" if target else "2026-11-30"
                    )
                columns = ["id", "user_id", *fields]
                if timestamp:
                    columns.append(timestamp)
                placeholders = ",".join("?" for _ in columns)
                db.execute(
                    f"INSERT INTO {table} ({','.join(columns)}) "
                    f"VALUES ({placeholders})",
                    values,
                )
                (inserted_expected if target else inserted_unrelated).append(row_id)

        expected_ids[table] = set(inserted_expected)
        unrelated_ids[table] = set(inserted_unrelated)

    snapshot = get_shared_brain_snapshot(
        db, "creator", limit=64, query="Parle-moi du velo rouge"
    )

    for table in searchable_fields:
        rows = snapshot[table]
        actual_ids = [row["id"] for row in rows]
        assert expected_ids[table].issubset(actual_ids), (
            f"{table} must match every declared searchable column"
        )
        assert all(
            actual_ids.index(row_id) < actual_ids.index(unrelated_id)
            for row_id in expected_ids[table]
            for unrelated_id in unrelated_ids[table]
        ), f"{table} must rank every matching row ahead of unrelated rows"

    db.close()



def test_query_accent_ranking_covers_each_memories_v19_searchable_field():
    from memory.episodic_memory import init_memory_tables

    db = make_db()
    init_memory_tables(db)
    rows = (
        (1, "Un vélo rouge", "objet", "[]", 1, "2000-01-01"),
        (2, "Un objet roulant", "bicyclette", "[]", 1, "2000-01-01"),
        (3, "Un trajet à pédales", "objet", '["cycle ancien"]', 1, "2000-01-01"),
        (4, "Cuisine ancienne", "recette", '["four"]', 5, "2026-11-30"),
    )
    for row_id, content, category, tags, importance, updated_at in rows:
        db.execute(
            """INSERT INTO memories_v19 (
                id, user_id, content, category, tags, importance,
                source_type, confidence, access_count, created_at, updated_at
            ) VALUES (?, 'creator', ?, ?, ?, ?, 'taught', 0.9, 0,
                      '2000-01-01T00:00:00+00:00', ?)""",
            (row_id, content, category, tags, importance, updated_at),
        )
    db.execute(
        """INSERT INTO memories_v19 (
            id, user_id, content, category, tags, importance,
            source_type, confidence, access_count, created_at, updated_at
        ) VALUES (5, 'other-user', 'Un vélo rouge', 'objet', '[]', 5,
                  'taught', 0.9, 0, '2026-11-30', '2026-11-30')"""
    )

    for query, expected_id in (
        ("Parle-moi du velo", 1),
        ("Parle-moi de la bicyclette", 2),
        ("Parle-moi du cycle", 3),
    ):
        snapshot = get_shared_brain_snapshot(
            db, "creator", limit=8, query=query
        )
        memories = snapshot["memories"]
        assert memories[0]["id"] == expected_id
        assert all(row["user_id"] == "creator" for row in memories)

    db.close()

def test_query_accent_ranking_prefers_linked_sensory_word_associations():
    db = make_db()
    db.execute("""
        CREATE TABLE word_visual_associations (
            id INTEGER PRIMARY KEY, user_id TEXT, word TEXT,
            observation_id TEXT, evidence TEXT, created_at TEXT
        )
    """)
    db.execute(
        "INSERT INTO sensory_observations VALUES "
        "('linked-old','creator','vision','Un objet près de la porte','camera',0.0,'{}','2000-01-01')"
    )
    db.execute(
        "INSERT INTO sensory_observations VALUES "
        "('recent-content','creator','vision','Un éléphant gris dans le jardin','camera',0.0,'{}','2026-11-30')"
    )
    db.execute(
        "INSERT INTO sensory_observations VALUES "
        "('other-user','other-user','vision','Un éléphant dans une pièce','camera',0.0,'{}','2026-11-30')"
    )
    db.execute(
        "INSERT INTO word_visual_associations VALUES "
        " (1,'creator','éléphant','linked-old','association enseignée','2000-01-01'),"
        " (2,'other-user','éléphant','other-user','association privée','2026-11-30')"
    )

    snapshot = get_shared_brain_snapshot(
        db, "creator", limit=8, query="Parle-moi de elephant"
    )
    observations = snapshot["sensory_observations"]
    assert observations[0]["observation_id"] == "linked-old"
    assert all(row["user_id"] == "creator" for row in observations)
    db.close()

def test_query_ranks_world_entity_type_and_relation_predicate_with_accent_folding():
    db = make_db()
    db.executescript("""
        CREATE TABLE world_entities (
            id TEXT PRIMARY KEY, user_id TEXT, entity_type TEXT,
            properties_json TEXT, source_type TEXT, confidence REAL,
            last_observed_at TEXT
        );
        CREATE TABLE world_relations (
            id INTEGER PRIMARY KEY, user_id TEXT, subject_id TEXT,
            predicate TEXT, object_id TEXT, source_type TEXT,
            confidence REAL, updated_at TEXT
        );
    """)
    db.execute(
        "INSERT INTO world_entities VALUES "
        "('companion-old','creator','compagnon','{}','taught',1.0,'2000-01-01'),"
        "('unrelated-new','creator','objet','{}','observed',0.2,'2099-01-01'),"
        "('private-match','alice','compagnon','{}','confirmed',1.0,'2099-01-01')"
    )
    db.execute(
        "INSERT INTO world_relations VALUES "
        "(1,'creator','companion-old','protège','creator','taught',1.0,'2000-01-01'),"
        "(2,'creator','unrelated-new','près_de','maison','observed',0.2,'2099-01-01'),"
        "(3,'alice','private-match','protège','alice','confirmed',1.0,'2099-01-01')"
    )

    entity_snapshot = get_shared_brain_snapshot(
        db, "creator", limit=8, query="Parle-moi du compagnon"
    )
    relation_snapshot = get_shared_brain_snapshot(
        db, "creator", limit=8, query="Qui protege qui ?"
    )

    assert entity_snapshot["world_entities"][0]["id"] == "companion-old"
    assert relation_snapshot["world_relations"][0]["id"] == 1
    assert all(row["user_id"] == "creator" for row in entity_snapshot["world_entities"])
    assert all(row["user_id"] == "creator" for row in relation_snapshot["world_relations"])
    db.close()


def test_object_experience_query_searches_each_evidence_field_with_accent_folding():
    db = make_db()
    db.executescript("""
        CREATE TABLE autobiographical_events (
            id INTEGER PRIMARY KEY, user_id TEXT NOT NULL,
            source_conversation_id INTEGER, actor TEXT NOT NULL,
            event_type TEXT NOT NULL, content TEXT NOT NULL,
            happened_at TEXT NOT NULL, importance INTEGER NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE object_experiences (
            id INTEGER PRIMARY KEY, user_id TEXT NOT NULL,
            object_id TEXT NOT NULL, action TEXT NOT NULL,
            outcome TEXT NOT NULL, evidence TEXT NOT NULL,
            source_type TEXT NOT NULL, confidence REAL NOT NULL,
            created_at TEXT NOT NULL, autobiographical_event_id INTEGER
        );
    """)
    db.executemany(
        "INSERT INTO autobiographical_events VALUES (?,?,?,?,?,?,?,?,?)",
        [
            (11, "creator", 101, "user", "user_statement",
             "Un éléphant gris aperçu dans le jardin", "2000-01-01", 4, "2000-01-01"),
            (22, "other-user", 202, "user", "user_statement",
             "Un éléphant gris aperçu dans le jardin", "2099-01-01", 4, "2099-01-01"),
        ],
    )
    db.executemany(
        "INSERT INTO object_experiences VALUES (?,?,?,?,?,?,?,?,?,?)",
        [
            (1, "creator", "objet-1", "pousser", "rouler",
             "vélo rouge confirmé", "taught", 1.0, "2000-01-01", 11),
            (2, "creator", "objet-2", "observer", "immobile",
             "aucun indice pertinent", "observed", 0.2, "2099-01-01", None),
            (3, "other-user", "objet-3", "pousser", "rouler",
             "vélo rouge confirmé", "confirmed", 1.0, "2099-01-01", 22),
        ],
    )

    for query in ("Qui a poussé ?", "Qu'est-ce qui a roulé ?",
                  "Quelle preuve pour le velo rouge ?", "Parle-moi de l'elephant"):
        snapshot = get_shared_brain_snapshot(db, "creator", limit=8, query=query)
        experiences = snapshot["object_experiences"]
        assert experiences[0]["id"] == 1, query
        assert all(row["user_id"] == "creator" for row in experiences), query

    db.close()

def test_place_memory_query_searches_all_text_fields_with_accent_and_consent():
    db = make_db()
    db.executescript("""
        CREATE TABLE spatial_sessions (
            session_id TEXT PRIMARY KEY, user_id TEXT, device_label TEXT,
            consented INTEGER, started_at TEXT, ended_at TEXT, created_at TEXT
        );
        CREATE TABLE place_memories (
            place_id TEXT PRIMARY KEY, user_id TEXT, label TEXT, description TEXT,
            visual_signature TEXT, session_id TEXT, latitude REAL, longitude REAL,
            confidence REAL, identity_status TEXT, candidate_place_id TEXT,
            similarity_score REAL, confirmation_evidence TEXT, confirmed_at TEXT,
            first_seen_at TEXT, last_seen_at TEXT, observations_count INTEGER,
            created_at TEXT, updated_at TEXT
        );
    """)
    db.executemany(
        "INSERT INTO spatial_sessions VALUES (?,?,?,?,?,?,?)",
        [
            ("allowed", "creator", "phone", 1, "2000-01-01", None, "2000-01-01"),
            ("denied", "creator", "phone", 0, "2099-01-01", None, "2099-01-01"),
            ("other", "other-user", "phone", 1, "2099-01-01", None, "2099-01-01"),
        ],
    )
    places = [
        ("allowed-place", "creator", "Mairie", "Bâtiment ancien",
         "façade en pierre", "allowed", "Nom vérifié", "2000-01-01"),
        ("denied-place", "creator", "Mairie", "Bâtiment ancien",
         "façade en pierre", "denied", "Nom vérifié", "2099-01-01"),
        ("other-place", "other-user", "Mairie", "Bâtiment ancien",
         "façade en pierre", "other", "Nom vérifié", "2099-01-01"),
    ]
    for place_id, user_id, label, description, signature, session_id, evidence, stamp in places:
        db.execute(
            """INSERT INTO place_memories
               (place_id,user_id,label,description,visual_signature,session_id,
                confidence,identity_status,similarity_score,confirmation_evidence,
                first_seen_at,last_seen_at,observations_count,created_at,updated_at)
               VALUES (?,?,?,?,?,?,0.8,'unconfirmed',0.5,?,?,?,1,?,?)""",
            (place_id, user_id, label, description, signature, session_id,
             evidence, stamp, stamp, stamp, stamp),
        )

    for query in ("mairie", "batiment", "facade", "pierre", "verifie"):
        snapshot = get_shared_brain_snapshot(db, "creator", limit=8, query=query)
        places = snapshot["place_memories"]
        assert places, query
        assert places[0]["place_id"] == "allowed-place", query
        assert all(row["user_id"] == "creator" for row in places), query
        assert all(row["place_id"] != "denied-place" for row in places), query

    db.close()



def test_query_recalls_accented_vocabulary_and_word_visual_associations_without_promotion():
    db = make_db()
    db.executescript("""
        CREATE TABLE word_visual_associations (
            id INTEGER PRIMARY KEY, user_id TEXT, word TEXT,
            observation_id TEXT, evidence TEXT, created_at TEXT
        );
    """)
    db.executemany(
        "INSERT INTO personal_vocabulary VALUES (?,?,?,?,?,?,?,?,?)",
        [
            (1, "creator", "éléphant", "animal observé", "heard", 1,
             "exposition confirmée", "2000-01-01", "2000-01-01"),
            (2, "creator", "cuisine", "préparation", "known", 8,
             "ancien", "2099-01-01", "2099-01-01"),
            (3, "other-user", "éléphant", "privé", "known", 9,
             "privé", "2099-01-01", "2099-01-01"),
        ],
    )
    db.executemany(
        "INSERT INTO word_visual_associations VALUES (?,?,?,?,?,?)",
        [
            (1, "creator", "éléphant", "vision-old", "association enseignée", "2000-01-01"),
            (2, "other-user", "éléphant", "vision-private", "privé", "2099-01-01"),
        ],
    )

    snapshot = get_shared_brain_snapshot(
        db, "creator", limit=8, query="Parle-moi de elephant"
    )
    assert snapshot["vocabulary"][0]["word"] == "éléphant"
    assert snapshot["vocabulary"][0]["state"] == "heard"
    assert [row["word"] for row in snapshot["word_visual_associations"]] == ["éléphant"]
    assert all(row["user_id"] == "creator" for row in snapshot["vocabulary"])
    assert all(row["user_id"] == "creator" for row in snapshot["word_visual_associations"])
    db.close()


def test_snapshot_rolls_back_when_owned_read_commit_fails():
    from cognition.shared_brain import _consistent_read_snapshot

    db = make_db()

    class CommitFailingConnection:
        def __init__(self, connection):
            self.connection = connection
            self.rollback_called = False

        @property
        def in_transaction(self):
            return self.connection.in_transaction

        def execute(self, sql, parameters=()):
            return self.connection.execute(sql, parameters)

        def commit(self):
            raise sqlite3.OperationalError("simulated read commit failure")

        def rollback(self):
            self.rollback_called = True
            return self.connection.rollback()

    checked = CommitFailingConnection(db)
    try:
        with _consistent_read_snapshot(checked):
            pass
    except sqlite3.OperationalError as exc:
        assert "simulated read commit failure" in str(exc)
    else:
        raise AssertionError("A failed snapshot commit must remain visible")

    assert checked.rollback_called is True
    assert not db.in_transaction
    db.close()


def test_snapshot_preserves_commit_error_when_rollback_also_fails():
    from cognition.shared_brain import _consistent_read_snapshot

    db = make_db()

    class CommitAndRollbackFailingConnection:
        def __init__(self, connection):
            self.connection = connection
            self.rollback_called = False

        @property
        def in_transaction(self):
            return self.connection.in_transaction

        def execute(self, sql, parameters=()):
            return self.connection.execute(sql, parameters)

        def commit(self):
            raise sqlite3.OperationalError("original snapshot commit failure")

        def rollback(self):
            self.rollback_called = True
            raise sqlite3.OperationalError("secondary rollback failure")

    checked = CommitAndRollbackFailingConnection(db)
    try:
        with _consistent_read_snapshot(checked):
            pass
    except sqlite3.OperationalError as exc:
        assert str(exc) == "original snapshot commit failure"
    else:
        raise AssertionError("The original commit failure must remain visible")

    assert checked.rollback_called is True
    # The wrapper deliberately cannot complete rollback; this test proves
    # exception precedence, not that a broken driver can always be recovered.
    db.rollback()
    assert not db.in_transaction
    db.close()

def test_shared_brain_json_decoder_rejects_nonstandard_and_deep_json():
    from cognition.shared_brain import _decode_json_fields

    decoded = _decode_json_fields({
        "metadata_json": '{"confidence": NaN}',
        "properties_json": '{"weight": Infinity}',
        "evidence_json": "[" * 1200 + "]" * 1200,
        "details": '{"valid": true}',
    })

    assert decoded["metadata"] is None
    assert decoded["properties"] is None
    assert decoded["evidence"] is None
    assert decoded["details"] == {"valid": True}
    assert "metadata_json" not in decoded
    assert "properties_json" not in decoded
    assert "evidence_json" not in decoded



def test_snapshot_batches_module_totals_into_one_aggregate_query():
    db = make_db()
    db.execute(
        "INSERT INTO personal_vocabulary VALUES "
        "(1,'creator','bonjour','','heard',1,'','t0','t1')"
    )
    db.execute(
        "INSERT INTO personal_vocabulary VALUES "
        "(2,'alice','salut','','heard',1,'','t0','t1')"
    )
    db.execute(
        "INSERT INTO memories VALUES "
        "(1,'creator','general','souvenir',3,'[]',0,'t0','t1')"
    )

    class QueryCountingConnection:
        def __init__(self, connection):
            self.connection = connection
            self.aggregate_queries = []

        @property
        def in_transaction(self):
            return self.connection.in_transaction

        def execute(self, sql, parameters=()):
            if "COUNT(*)" in sql.upper():
                self.aggregate_queries.append(sql)
            return self.connection.execute(sql, parameters)

        def commit(self):
            return self.connection.commit()

        def rollback(self):
            return self.connection.rollback()

    checked = QueryCountingConnection(db)
    snapshot = get_shared_brain_snapshot(checked, "creator")

    assert len(checked.aggregate_queries) == 1
    assert "UNION ALL" not in checked.aggregate_queries[0]
    assert snapshot["statistics"]["totals"]["vocabulary"] == 1
    # V19 is optional; the legacy memories table remains the count source.
    assert snapshot["statistics"]["totals"]["memories"] == 1
    assert snapshot["statistics"]["totals"]["skills"] == 0
    db.close()


def test_shared_snapshot_retries_transient_transport_loss_on_fresh_connection(monkeypatch):
    import cognition.shared_brain as shared_brain

    calls = []
    expected = {"snapshot_version": "35.0"}

    class ConnectionContext:
        def __init__(self, number):
            self.number = number

        def __enter__(self):
            calls.append(("open", self.number))
            return self

        def __exit__(self, exc_type, exc, tb):
            calls.append(("close", self.number))

    def factory():
        return ConnectionContext(len([item for item in calls if item[0] == "open"]) + 1)

    attempts = []

    def flaky_snapshot(db, user_id, limit=8, query=""):
        attempts.append(db.number)
        if len(attempts) == 1:
            raise ValueError(
                "Hrana: http error: connection closed before message completed"
            )
        return expected

    monkeypatch.setattr(shared_brain, "get_shared_brain_snapshot", flaky_snapshot)
    result = shared_brain.get_shared_brain_snapshot_with_retry(
        factory, "creator", limit=8, query="bonjour"
    )

    assert result is expected
    assert attempts == [1, 2]
    assert calls == [("open", 1), ("close", 1), ("open", 2), ("close", 2)]


def test_shared_snapshot_does_not_retry_schema_or_authentication_errors(monkeypatch):
    import cognition.shared_brain as shared_brain

    opened = []

    class ConnectionContext:
        def __enter__(self):
            opened.append(True)
            return self

        def __exit__(self, exc_type, exc, tb):
            pass

    def factory():
        return ConnectionContext()

    def broken_snapshot(*args, **kwargs):
        raise ValueError("no such table: memories_v19")

    monkeypatch.setattr(shared_brain, "get_shared_brain_snapshot", broken_snapshot)
    try:
        shared_brain.get_shared_brain_snapshot_with_retry(factory, "creator")
    except ValueError as exc:
        assert "no such table" in str(exc)
    else:
        raise AssertionError("A schema error must remain visible")
    assert len(opened) == 1
