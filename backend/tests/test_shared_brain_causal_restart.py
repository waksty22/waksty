"""Prove supervised causal-learning history survives a process restart."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path


def test_shared_brain_reloads_causal_evidence_in_a_fresh_process(
    monkeypatch, tmp_path
):
    """A fresh process restores the hypothesis and its evaluated evidence."""
    import server
    from learning.causal_learning import (
        evaluate_experiment,
        init_causal_learning_tables,
        plan_experiment,
        propose_hypothesis,
        record_observation,
    )

    database_path = tmp_path / "fresh-process-causal.sqlite3"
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
        init_causal_learning_tables(db)
        observation = record_observation(
            db, "creator", "plante arrosée", "terre humide",
            context="simulation locale", source_type="observed",
            evidence="Observation de test isolée", confidence=0.7,
        )
        hypothesis = propose_hypothesis(
            db, "creator", observation["id"],
            "L'arrosage augmente l'humidité du sol",
            "Le sol sera plus humide après arrosage",
            confidence=0.4,
        )
        experiment = plan_experiment(
            db, "creator", hypothesis["id"],
            environment="simulation",
            procedure="Comparer deux mesures simulées",
            prediction="La mesure après arrosage augmente",
            supervisor_approved=True,
        )
        outcome = evaluate_experiment(
            db, "creator", experiment["id"],
            observed_result="Mesure simulée supérieure",
            evaluation="inconclusive",
        )
        other_observation = record_observation(
            db, "another-user", "secret event", "secret outcome",
            evidence="Ne doit pas fuiter", confidence=0.6,
        )
        other_hypothesis = propose_hypothesis(
            db, "another-user", other_observation["id"],
            "Hypothèse privée", "Effet privé", confidence=0.3,
        )
        assert outcome["status"] == "uncertain"
        assert other_hypothesis["id"] > 0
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
    hypotheses = snapshot.get("causal_hypotheses", [])
    restored = next(
        (row for row in hypotheses if row.get("statement") == "L'arrosage augmente l'humidité du sol"),
        None,
    )
    assert restored is not None
    assert restored["status"] == "uncertain"
    assert restored["evidence_count"] == 1

    experiments = snapshot.get("causal_experiments", [])
    restored_experiment = next(
        (row for row in experiments if row.get("prediction") == "La mesure après arrosage augmente"),
        None,
    )
    assert restored_experiment is not None
    assert restored_experiment["status"] == "completed"
    assert restored_experiment["evaluation"] == "inconclusive"
    assert all(row.get("statement") != "Hypothèse privée" for row in hypotheses)
