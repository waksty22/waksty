import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from learning.language import init_language_tables
from learning.sensory import init_sensory_tables, record_observation


@pytest.fixture
def db():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    init_language_tables(connection)
    init_sensory_tables(connection)
    yield connection
    connection.close()


def test_record_observation_rejects_deeply_nested_metadata_without_writing(db):
    nested = {}
    current = nested
    for _ in range(1500):
        child = {}
        current["child"] = child
        current = child

    with pytest.raises(ValueError, match="sérialisables en JSON"):
        record_observation(
            db, "creator", "vision", "Objet", "camera",
            metadata={"nested": nested},
        )

    assert db.execute(
        "SELECT COUNT(*) FROM sensory_observations"
    ).fetchone()[0] == 0
    assert not db.in_transaction


def test_record_observation_rejects_circular_metadata_without_writing(db):
    metadata = {}
    metadata["self"] = metadata

    with pytest.raises(ValueError, match="sérialisables en JSON"):
        record_observation(
            db, "creator", "vision", "Objet", "camera",
            metadata=metadata,
        )

    assert db.execute(
        "SELECT COUNT(*) FROM sensory_observations"
    ).fetchone()[0] == 0


def test_persisted_metadata_rejects_exponent_overflow_without_normalizing_it():
    from learning.sensory import _load_strict_metadata

    with pytest.raises(ValueError, match="métadonnées.*invalides"):
        _load_strict_metadata('{"confidence": 1e999}')


def test_record_observation_rejects_oversized_metadata_without_writing(db):
    oversized = {"payload": "x" * (64 * 1024)}

    with pytest.raises(ValueError, match="65536 octets"):
        record_observation(
            db, "creator", "vision", "Objet", "camera",
            metadata=oversized,
        )

    assert db.execute(
        "SELECT COUNT(*) FROM sensory_observations"
    ).fetchone()[0] == 0
    assert not db.in_transaction


def test_record_observation_accepts_metadata_at_the_size_limit(db):
    from learning.sensory import MAX_SENSORY_METADATA_BYTES

    prefix = '{"payload": "'
    suffix = '"}'
    payload = "x" * (MAX_SENSORY_METADATA_BYTES - len(prefix) - len(suffix))
    result = record_observation(
        db, "creator", "vision", "Objet", "camera",
        metadata={"payload": payload},
    )

    assert result["metadata"]["payload"] == payload
    stored = db.execute(
        "SELECT LENGTH(metadata_json) FROM sensory_observations WHERE observation_id=?",
        (result["observation_id"],),
    ).fetchone()[0]
    assert stored == MAX_SENSORY_METADATA_BYTES

def test_record_observation_rejects_non_utf8_metadata_without_writing(db):
    with pytest.raises(ValueError, match="JSON UTF-8 valide"):
        record_observation(
            db, "creator", "vision", "Objet", "camera",
            metadata={"label": "\ud800"},
        )

    assert db.execute(
        "SELECT COUNT(*) FROM sensory_observations"
    ).fetchone()[0] == 0
    assert not db.in_transaction
