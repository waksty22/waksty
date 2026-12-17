"""Exercise the local runner with synthetic input, never a human validation."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest

from scripts.observe_g4_longitudinal import DB_NAME, MARKER, require_session

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "observe_g4_longitudinal.py"


def run(action, directory, *, data=None, extra_env=None):
    env = os.environ.copy()
    for key in ("RENDER_SERVICE_ID", "RENDER_INSTANCE_ID", "RENDER_EXTERNAL_URL", "RENDER"):
        env.pop(key, None)
    env.update({"CHAPPIE_STORAGE_BACKEND": "turso", "TURSO_DATABASE_URL": "libsql://invalid.example.invalid",
                "TURSO_AUTH_TOKEN": "synthetic-not-a-secret", "GEMINI_API_KEY": "synthetic-not-a-secret"})
    env.update(extra_env or {})
    return subprocess.run([sys.executable, str(SCRIPT), action, str(directory)], input=data,
                          capture_output=True, text=True, timeout=30, env=env)


def test_local_runner_preserves_actual_dates_and_no_human_claim(tmp_path):
    directory = tmp_path / "new-session"
    created = run("init", directory)
    assert created.returncode == 0, created.stderr
    for _ in range(3):
        result = run("observe", directory, data="Comment apprendre les couleurs ?\n\n")
        assert result.returncode == 0, result.stderr
    result = run("report", directory)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["human_acceptance_verified"] is False
    assert report["disposition"]["tendency"] == "curious"
    assert 1 <= report["longitudinal_disposition"]["observed_days"] <= 2  # UTC midnight can intervene
    assert not report["longitudinal_disposition"]["sufficient_evidence"]
    assert report["longitudinal_disposition"]["tendency"] == "undetermined"
    assert report["read_only"] and report["requires_supervisor_approval"]
    with sqlite3.connect(directory / DB_NAME) as db:
        assert db.execute("SELECT count(*) FROM affective_history").fetchone()[0] == 3


def test_refuses_existing_or_unmarked_database_and_render(tmp_path):
    existing = tmp_path / "existing"
    existing.mkdir()
    path = existing / DB_NAME
    path.write_bytes(b"not a test database")
    assert run("init", existing).returncode != 0
    assert run("observe", existing, data="synthetic\n\n").returncode != 0
    assert path.read_bytes() == b"not a test database"
    blocked = tmp_path / "render"
    assert run("init", blocked, extra_env={"RENDER": "true"}).returncode != 0
    assert not blocked.exists()


def test_rejects_replaced_database_with_wrong_session_marker(tmp_path):
    first, second = tmp_path / "first", tmp_path / "second"
    assert run("init", first).returncode == 0
    assert run("init", second).returncode == 0
    (first / DB_NAME).write_bytes((second / DB_NAME).read_bytes())
    with pytest.raises(ValueError, match="n'appartient pas"):
        require_session(first)
    assert run("observe", first, data="synthetic\n\n").returncode != 0


def test_rejects_symlink_or_hardlink_on_observation_files(tmp_path):
    folder = tmp_path / "session"
    assert run("init", folder).returncode == 0
    db = folder / DB_NAME
    other = tmp_path / "other-link"
    try:
        os.link(db, other)
    except OSError:
        pytest.skip("Hard links unsupported")
    with pytest.raises(ValueError):
        require_session(folder)
    other.unlink()
    marker = folder / MARKER
    other = tmp_path / "marker-copy"
    marker.rename(other)
    try:
        marker.symlink_to(other)
    except OSError:
        pytest.skip("Symlinks unsupported")
    with pytest.raises(ValueError):
        require_session(folder)


def test_shareable_progress_excludes_private_topics_and_cannot_certify(tmp_path):
    directory = tmp_path / "session"
    assert run("init", directory).returncode == 0
    start = json.loads(run("progress", directory).stdout)
    assert start["missing_observed_days"] == 6 and start["missing_span_days"] == 14
    for _ in range(3):
        result = run("observe", directory, data="Comment apprendre ?\nSujetConfidentiel\nResultatConfidentiel\n")
        assert result.returncode == 0, result.stderr
    response = run("progress", directory)
    status = json.loads(response.stdout)
    assert status["observed_days"] in (1, 2)
    assert status["observed_days"] + status["missing_observed_days"] == 6
    assert status["human_acceptance_verified"] is False
    for field in ("Confidentiel", "prompt", "source_id", "evidence_ids", "session_id", "topic"):
        assert field not in response.stdout
