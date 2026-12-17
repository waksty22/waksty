"""Non-destructive guards for the opt-in A3 remote acceptance recipe."""
import pytest

from scripts.verify_a3_isolated_turso import (
    EXPECTED_HOST, Fixture, Meter, SafetyRefusal, remote_settings, objects,
)
from storage.connection_factory import StorageSettings, open_storage_connection

TEST_URL = "libsql://" + EXPECTED_HOST
PRODUCTION = "libsql://synthetic-production.example.invalid"


@pytest.mark.parametrize("url,token,prod", [
    ("", "fixture-token", PRODUCTION),
    (TEST_URL, "", PRODUCTION),
    (TEST_URL, "fixture-token", ""),
    ("libsql://different.example.invalid", "fixture-token", PRODUCTION),
    (TEST_URL + ".example.invalid", "fixture-token", PRODUCTION),
    (TEST_URL + "?token=hidden", "fixture-token", PRODUCTION),
    (TEST_URL + "/v2/pipeline", "fixture-token", PRODUCTION),
    ("libsql://name@" + EXPECTED_HOST, "fixture-token", PRODUCTION),
    ("https://" + EXPECTED_HOST, "fixture-token", PRODUCTION),
    (TEST_URL, "fixture-token", "https://" + EXPECTED_HOST),
])
def test_remote_identity_refuses_unsafe_targets_before_connection(url, token, prod):
    with pytest.raises(SafetyRefusal):
        remote_settings(url, token, prod)


def test_remote_identity_accepts_only_existing_test_host():
    settings = remote_settings(TEST_URL, "fixture-token", PRODUCTION)
    assert settings.backend == "turso" and settings.turso_database_url == TEST_URL


@pytest.fixture
def fixture(tmp_path):
    settings = StorageSettings(backend="sqlite", sqlite_path=str(tmp_path / "guard.db"))
    meter = Meter(lambda: open_storage_connection(settings))
    schema = [("table", "conversations", "conversations",
               "CREATE TABLE conversations(user_id TEXT, content TEXT)")]
    return Fixture(meter, schema, "own-fixture-nonce")


def test_preexisting_schema_is_never_cleared(fixture):
    with fixture.meter.connect() as db:
        db.execute("CREATE TABLE unrelated(content TEXT)")
        db.execute("INSERT INTO unrelated VALUES ('preserve me')")
        db.commit()
    with pytest.raises(SafetyRefusal, match="not empty"):
        fixture.prepare()
    fixture.cleanup()
    with fixture.meter.connect() as db:
        assert db.execute("SELECT content FROM unrelated").fetchone()[0] == "preserve me"


def test_cleanup_refuses_unknown_marker(fixture):
    fixture.prepare()
    with fixture.meter.connect() as db:
        db.execute("UPDATE __chappie_a3_fixture SET nonce='different-run'")
        db.commit()
    with pytest.raises(SafetyRefusal, match="another run"):
        fixture.cleanup()
    with fixture.meter.connect() as db:
        assert db.execute("SELECT nonce FROM __chappie_a3_fixture").fetchone()[0] == "different-run"


def test_cleanup_refuses_nonfixture_owner(fixture):
    fixture.prepare()
    with fixture.meter.connect() as db:
        db.execute("INSERT INTO conversations VALUES ('unexpected-owner','preserve me')")
        db.commit()
    with pytest.raises(SafetyRefusal, match="non-fixture owner"):
        fixture.cleanup()
    with fixture.meter.connect() as db:
        assert db.execute("SELECT content FROM conversations").fetchone()[0] == "preserve me"


def test_cleanup_refuses_unexpected_schema(fixture):
    fixture.prepare()
    with fixture.meter.connect() as db:
        db.execute("CREATE TABLE unrelated(content TEXT)")
        db.commit()
    with pytest.raises(SafetyRefusal, match="unexpected schema"):
        fixture.cleanup()
    with fixture.meter.connect() as db:
        assert {name for _, name, _, _ in objects(db)} == {
            "__chappie_a3_fixture", "conversations", "unrelated",
        }


def test_cleanup_removes_only_owned_fixture_and_verifies_empty(fixture):
    fixture.prepare()
    with fixture.meter.connect() as db:
        db.execute("INSERT INTO conversations VALUES ('creator','synthetic')")
        db.commit()
    fixture.cleanup()
    with fixture.meter.connect() as db:
        assert objects(db) == []
