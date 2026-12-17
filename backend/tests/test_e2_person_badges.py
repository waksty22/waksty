"""Synthetic pseudonyms only. No human acceptance is inferred from this file."""
from contextlib import closing
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from cognition import person_badges as badges
from scripts import observe_e2 as cli

OK = {"participant_agrees": True, "supervisor_approved": True}
CONFIRM = {"participant_confirms": True, "supervisor_confirms": True}


@pytest.fixture
def store(tmp_path):
    db, owner = cli.open_exercise(tmp_path / "offline", create=True)
    with closing(db):
        yield db, owner


@pytest.mark.parametrize("role", list(OK))
@pytest.mark.parametrize("answer", [False, None, "true", 1])
def test_no_implicit_consent_even_for_recognition_and_corrections(store, role, answer):
    db, owner = store
    invalid = {**OK, role: answer}
    before = db.total_changes
    with pytest.raises(ValueError):
        badges.enroll(db, owner, "Test", **invalid)
    assert db.total_changes == before
    token = badges.enroll(db, owner, "Test", **OK)
    proposed = badges.candidate(db, owner, token, **OK)
    with pytest.raises(ValueError):
        badges.candidate(db, owner, token, **invalid)
    with pytest.raises(ValueError):
        badges.correct(db, owner, token, 1, "Autre", **invalid)
    with pytest.raises(ValueError):
        badges.confirm(db, owner, token, proposed, **dict(zip(CONFIRM, invalid.values())))
    assert badges.candidate(db, owner, token, **OK) == proposed


def test_identification_rechecks_consent_after_concurrent_edit_and_withdrawal(store, tmp_path, monkeypatch):
    db, owner = store
    path = tmp_path / "offline"
    with db:
        badge = badges.enroll(db, owner, "Étoile", **OK)
        other = badges.enroll(db, "other", "Étoile", **OK)
    assert badge.encode() not in (path / cli.DB).read_bytes()
    assert badges.candidate(db, owner, other, **OK) is None
    assert badges.candidate(db, owner, "0" * 32, **OK) is None
    assert not badges.revoke(db, "other", badge)
    assert not badges.correct(db, "other", badge, 1, "Soleil", **OK)
    db.commit()
    with pytest.raises(sqlite3.IntegrityError), db:
        badges.enroll(db, owner, "E\u0301TOILE", **OK)
    proposed = badges.candidate(db, owner, badge, **OK)
    assert badges.confirm(db, owner, badge, proposed, **CONFIRM) == "Étoile"
    writer, same = cli.open_exercise(path)
    with closing(writer):
        with writer:
            assert badges.correct(writer, same, badge, 1, "Soleil", **OK)
        assert not badges.confirm(db, owner, badge, proposed, **CONFIRM)
        with db:
            assert not badges.correct(db, owner, badge, 1, "Lune", **OK)
        updated = badges.candidate(db, owner, badge, **OK)
        assert updated == {"alias": "Soleil", "revision": 2}
        with writer:
            assert badges.revoke(writer, same, badge)
        assert not badges.confirm(db, owner, badge, updated, **CONFIRM)
    with db:
        assert not badges.correct(db, owner, badge, 2, "Lune", **OK)
        assert not badges.revoke(db, owner, badge)
        assert badges.candidate(db, "other", other, **OK)["alias"] == "Étoile"
    assert db.execute("SELECT alias, alias_key, revision FROM participant_badges WHERE owner=?",
                      (owner,)).fetchone() == (None, None, 0)
    # Force a collision. A withdrawn code cannot be reissued even by mistake.
    monkeypatch.setattr(badges.secrets, "token_hex", lambda _: badge)
    with pytest.raises(sqlite3.IntegrityError), db:
        badges.enroll(db, owner, "Soleil", **OK)


def test_withdrawal_survives_abrupt_exit_and_fresh_process(tmp_path):
    path = tmp_path / "exercise"
    code = """
import os, sys
from pathlib import Path
from scripts.observe_e2 import open_exercise
from cognition.person_badges import enroll, candidate, revoke
action = sys.argv[2]
db, owner = open_exercise(Path(sys.argv[1]), create=action == 'issue')
opt = dict(participant_agrees=True, supervisor_approved=True)
if action == 'issue':
    token = enroll(db, owner, 'Jaune', **opt)
    db.commit()
    print(token, flush=True)
else:
    token = input()
    if action == 'revoke':
        assert candidate(db, owner, token, **opt)
        assert revoke(db, owner, token)
        db.commit()
        os._exit(0)
    assert candidate(db, owner, token, **opt) is None
"""
    def run(action, token=""):
        return subprocess.run([sys.executable, "-c", code, str(path), action],
                              cwd=Path(cli.__file__).parents[1], env={"PATH": os.defpath},
                              text=True, input=token, capture_output=True, timeout=10, check=True).stdout
    token = run("issue")
    assert run("revoke", token) == run("verify", token) == ""


def test_terminal_refusal_without_secret_and_private_revocation(store, monkeypatch, capsys):
    db, owner = store
    with db:
        token = badges.enroll(db, owner, "Fictif", **OK)
    monkeypatch.setattr(cli, "getpass", lambda prompt: token)
    for answers in (["NON"], ["OUI", "NON"]):
        replies = iter(answers)
        monkeypatch.setattr("builtins.input", lambda prompt: next(replies))
        with pytest.raises(ValueError):
            cli.exercise(db, owner, "identify")
        assert "Fictif" not in capsys.readouterr().out
    cli.exercise(db, owner, "revoke")
    assert not badges.candidate(db, owner, token, **OK)
    assert token not in capsys.readouterr().out


def test_refuse_existing_or_redirected_store_and_deployment(tmp_path, monkeypatch):
    path = tmp_path / "foreign"
    path.mkdir()
    with pytest.raises(FileExistsError):
        cli.open_exercise(path, create=True)
    foreign = tmp_path / "external"
    with closing(sqlite3.connect(foreign)) as db:
        db.execute("CREATE TABLE unrelated (value TEXT)")
    original = foreign.read_bytes()
    (path / cli.DB).symlink_to(foreign)
    with pytest.raises(ValueError):
        cli.open_exercise(path)
    assert foreign.read_bytes() == original
    monkeypatch.setenv("RENDER_SERVICE_ID", "test")
    with pytest.raises(ValueError):
        cli.open_exercise(tmp_path / "refused", create=True)


def test_terminal_synthetic_full_supervised_path(store, monkeypatch, capsys):
    db, owner = store

    def execute(action, *answers):
        replies = iter(answers)
        monkeypatch.setattr("builtins.input", lambda prompt: next(replies))
        cli.exercise(db, owner, action)
        return capsys.readouterr().out

    badge = execute("enroll", "OUI", "OUI", "Galet").split()[-1]
    monkeypatch.setattr(cli, "getpass", lambda prompt: badge)
    assert "Correction enregistrée" in execute("correct", "OUI", "OUI", "Violet")
    response = execute("identify", "OUI", "OUI", "OUI", "OUI")
    assert "Violet" in response and "Rapprochement confirmé" in response
    assert "inactif" in execute("revoke")
    result = execute("identify", "OUI", "OUI")
    assert "Inconnu" in result and "Violet" not in result and badge not in result
