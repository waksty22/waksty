"""Prove the decision journal survives a real process restart."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path


def test_shared_brain_reloads_evaluated_decisions_in_a_fresh_process(
    monkeypatch, tmp_path
):
    """A fresh process restores decision choices and immutable outcomes."""
    import server
    from cognition.development import (
        evaluate_decision,
        init_development_tables,
        record_decision,
    )

    database_path = tmp_path / "fresh-process-decisions.sqlite3"
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.setenv("CHAPPIE_SQLITE_PATH", str(database_path))
    monkeypatch.setenv("CHAPPIE_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
    monkeypatch.delenv("TURSO_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("CHAPPIE_ALLOW_TURSO_MIGRATION", raising=False)
    monkeypatch.setattr(server, "DB_PATH", database_path)
    monkeypatch.setattr(server, "STORAGE_MIGRATION_PENDING_CUTOVER", False)
    server.init_db()

    with server.db_connection() as db:
        init_development_tables(db)
        decision = record_decision(
            db, "creator",
            "Quel prototype tester en simulation ?",
            ["prototype A", "prototype B"],
            chosen_option="prototype A",
            reasons="Choix de test documenté",
            evidence=["Comparaison locale"],
            confidence=0.6,
        )
        result = evaluate_decision(
            db, "creator", decision["id"],
            outcome="Le prototype A a échoué au test simulé.",
        )
        other = record_decision(
            db, "another-user", "Question privée",
            ["option secrète"], chosen_option="option secrète",
        )
        assert result["status"] == "evaluated"
        assert other["id"] > 0
        db.commit()

    backend_dir = Path(__file__).resolve().parents[1]
    child_env = os.environ.copy()
    child_env["CHAPPIE_STORAGE_BACKEND"] = "sqlite"
    child_env["CHAPPIE_SQLITE_PATH"] = str(database_path)
    child_env["CHAPPIE_DATA_DIR"] = str(tmp_path)
    child_env.pop("TURSO_DATABASE_URL", None)
    child_env.pop("TURSO_AUTH_TOKEN", None)
    child_env.pop("CHAPPIE_ALLOW_TURSO_MIGRATION", None)
    child_env["PYTHONPATH"] = os.pathsep.join(
        [str(backend_dir), child_env.get("PYTHONPATH", "")]
    )
    child_script = (
        "import json; import server; "
        "server.init_db(); "
        "with_context = server.db_connection(); "
        "db = with_context.__enter__(); "
        "snapshot = server.get_shared_brain_snapshot(db, 'creator'); "
        "print('SNAPSHOT_JSON=' + json.dumps(snapshot, ensure_ascii=False)); "
        "with_context.__exit__(None, None, None)"
    )
    result = subprocess.run(
        [sys.executable, "-c", child_script],
        cwd=backend_dir,
        env=child_env,
        capture_output=True,
        text=True,
        timeout=45,
        check=True,
    )

    snapshot_line = next(
        (
            line[len("SNAPSHOT_JSON="):]
            for line in result.stdout.splitlines()
            if line.startswith("SNAPSHOT_JSON=")
        ),
        None,
    )
    assert snapshot_line is not None, result.stdout + result.stderr
    snapshot = json.loads(snapshot_line)
    decisions = snapshot.get("decision_journal", [])
    restored = next(
        (row for row in decisions if row.get("question") == "Quel prototype tester en simulation ?"),
        None,
    )
    assert restored is not None
    assert restored["chosen_option"] == "prototype A"
    assert restored["outcome"] == "Le prototype A a échoué au test simulé."
    assert restored["status"] == "evaluated"
    assert restored["options"] == ["prototype A", "prototype B"]
    assert all(row.get("question") != "Question privée" for row in decisions)
