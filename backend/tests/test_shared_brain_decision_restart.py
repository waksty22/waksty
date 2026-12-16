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


def test_old_outcome_reaches_chat_and_live_history_despite_recent_partial_matches(tmp_path):
    backend = Path(__file__).resolve().parents[1]
    environment = os.environ.copy()
    environment.update(
        CHAPPIE_STORAGE_BACKEND="sqlite",
        CHAPPIE_DATA_DIR=str(tmp_path),
        CHAPPIE_SQLITE_PATH=str(tmp_path / "decisions.db"),
        GEMINI_API_KEY="",
        TURSO_DATABASE_URL="",
        TURSO_AUTH_TOKEN="",
    )
    writer = """
import server
from cognition.development import record_decision, evaluate_decision
server.init_db()
with server.db_connection() as db:
    for owner, result in [('creator', 'Échec en simulation'), ('other', 'Résultat privé')]:
        decision = record_decision(db, owner, 'Prototype boréal', ['A', 'B'], chosen_option='A')
        evaluate_decision(db, owner, decision['id'], result)
    for index in range(10):
        record_decision(db, 'creator', f'Prototype récent {index}', ['C'])
    db.execute("UPDATE decision_journal SET options_json='[null]' WHERE id=12")
    db.commit()
"""
    reader = """
import server
server.init_db()
for live in (False, True):
    result = server.build_untrusted_identity_context_message(
        'creator', 'prototype boreal', include_shared_snapshot=live,
    )
    message = result[0] if live else result
    assert message['role'] == 'user'
    text = message['parts'][0]['text']
    assert 'Résultat privé' not in text
    decisions = text.split('Décisions documentées :', 1)[1].split('Préférences documentées', 1)[0]
    assert 'Prototype boréal' in decisions
    assert 'Échec en simulation' in decisions
    assert 'evaluated' in decisions
    if live:
        assert result[1]['decision_journal'][0]['outcome'] == 'Échec en simulation'
"""
    for script in (writer, reader):
        result = subprocess.run(
            [sys.executable, "-c", script], cwd=backend, env=environment,
            capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 0, result.stderr
