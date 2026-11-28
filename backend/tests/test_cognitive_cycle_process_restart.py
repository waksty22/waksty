"""Process-restart proof for the durable cognitive-cycle journal."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


BACKEND = Path(__file__).resolve().parents[1]


def _run_isolated_process(database_path: Path, source: str) -> None:
    env = os.environ.copy()
    env["CHAPPIE_TEST_CYCLE_DB"] = str(database_path)
    env["PYTHONPATH"] = str(BACKEND) + os.pathsep + env.get("PYTHONPATH", "")
    result = subprocess.run(
        [sys.executable, "-c", source],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_cognitive_cycle_resumes_and_completes_in_fresh_processes(tmp_path):
    database_path = tmp_path / "cycle-restart.sqlite3"
    first_process = """
import os, sqlite3
from cognition.cycle import init_cognitive_cycle_tables, begin_cognitive_cycle, advance_cognitive_cycle
db = sqlite3.connect(os.environ["CHAPPIE_TEST_CYCLE_DB"])
db.row_factory = sqlite3.Row
init_cognitive_cycle_tables(db)
run = begin_cognitive_cycle(db, "creator", "chat:restart-proof")
for stage in ("perception", "memory", "learning"):
    run = advance_cognitive_cycle(db, "creator", run["id"], stage, {"operation": stage + "_ok"})
db.commit()
db.close()
"""
    _run_isolated_process(database_path, first_process)

    second_process = """
import os, sqlite3
from cognition.cycle import CYCLE_STAGES, advance_cognitive_cycle, get_cognitive_cycle
db = sqlite3.connect(os.environ["CHAPPIE_TEST_CYCLE_DB"])
db.row_factory = sqlite3.Row
run = db.execute("SELECT id FROM cognitive_cycle_runs WHERE user_id=? AND idempotency_key=?",
                 ("creator", "chat:restart-proof")).fetchone()
assert run is not None
state = get_cognitive_cycle(db, "creator", run["id"])
assert state["status"] == "running"
assert [event["stage"] for event in state["events"]] == list(CYCLE_STAGES[:3])
assert get_cognitive_cycle(db, "another-user", run["id"]) is None
for stage in CYCLE_STAGES[3:]:
    state = advance_cognitive_cycle(
        db, "creator", run["id"], stage, {"operation": stage + "_ok"}
    )
assert state["status"] == "completed"
db.commit()
db.close()
"""
    _run_isolated_process(database_path, second_process)

    third_process = """
import os, sqlite3
from cognition.cycle import CYCLE_STAGES, get_cognitive_cycle
db = sqlite3.connect(os.environ["CHAPPIE_TEST_CYCLE_DB"])
db.row_factory = sqlite3.Row
run = db.execute("SELECT id FROM cognitive_cycle_runs WHERE user_id=? AND idempotency_key=?",
                 ("creator", "chat:restart-proof")).fetchone()
state = get_cognitive_cycle(db, "creator", run["id"])
assert state["status"] == "completed"
assert [event["stage"] for event in state["events"]] == list(CYCLE_STAGES)
assert all(event["evidence"]["operation"].endswith("_ok") for event in state["events"])
assert get_cognitive_cycle(db, "another-user", run["id"]) is None
db.close()
"""
    _run_isolated_process(database_path, third_process)
