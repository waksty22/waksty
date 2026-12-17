from scripts.verify_local_portability import verify


def test_isolated_restart_and_rollback_preserve_the_newer_source(monkeypatch, tmp_path):
    sentinel = tmp_path / "untouched.sqlite"
    sentinel.write_bytes(b"synthetic")
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "turso")
    monkeypatch.setenv("TURSO_DATABASE_URL", "libsql://invalid.example.invalid")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "synthetic")
    monkeypatch.setenv("CHAPPIE_SQLITE_PATH", str(sentinel))
    result = verify()
    assert result == {"backend": "sqlite", "processes": 3, "original_messages": 4,
                      "restored_messages": 2, "human_acceptance_verified": False}
    assert sentinel.read_bytes() == b"synthetic"
