import sys, threading, concurrent.futures as cf
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "scripts")]
from accelerated_recipe_workspace import initialize_workspace
from accelerated_archive import restore_fresh, export_memory
from accelerated_brain import database, decide_live, converse
from tests.test_accelerated_shared_perception import shoe
from tests.test_sound_events import transient
from learning.sound_events import sound_event
from accelerated_visual_recipe import perceive, recall_visual
from tests.test_accelerated_volunteers import draw
import accelerated_vault as vault
import base64


def test_snapshot_multimodal_wal(tmp_path):
    root = tmp_path
    ws = Path(root) / "synthetic"
    initialize_workspace(ws)
    red = shoe((187, 34, 22))
    assert decide_live(ws, "red", "Ceci est un veltir.", True, red, True)[
        "visual_learned"
    ]
    assert converse(ws, "color", "Le veltir est vert.")["personal_learning"]
    assert converse(ws, "correct", "La couleur du veltir est corail au lieu de vert.")[
        "personal_learning"
    ]
    with database(ws) as db:
        sound_event(
            db,
            "creator",
            transient(),
            16000,
            label="milen",
            approved=True,
            evidence="test",
        )
    assert converse(ws, "sound", "Le veltir fait le son milen.")["personal_learning"]
    with database(ws) as db:
        assert db.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "UPDATE object_properties SET property_value='ghost' WHERE property_key='couleur'"
        )
        file = Path(root) / "record.ceui"
        file.write_bytes(export_memory(ws, "synthetic password 890"))
        db.rollback()
    copy = restore_fresh(file, "synthetic password 890", Path(root) / "other")
    m, s = perceive(red[2:], red[0], red[1])
    assert recall_visual(copy, m, s)["candidate"] == "veltir"
    assert (
        "corail"
        in converse(copy, "recall", "De quelle couleur est le veltir ?")["reply"]
    )
    assert (
        "milen"
        in converse(copy, "recallsound", "Quel bruit produit le veltir ?")["reply"]
    )
    with database(copy) as db:
        assert (
            sound_event(db, "creator", transient(0.85), 16000, approved=True)[
                "candidate"
            ]
            == "milen"
        )
        assert not db.execute(
            "SELECT COUNT(*) FROM object_properties WHERE property_value='ghost'"
        ).fetchone()[0]
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_revoke_during_encryption(tmp_path, monkeypatch):
    ws = tmp_path / "local"
    initialize_workspace(ws)
    version = vault.revision(ws, "face:1")
    original = vault.seal
    started, proceed = threading.Event(), threading.Event()

    def delayed(*args):
        data = original(*args)
        started.set()
        assert proceed.wait(4)
        return data

    monkeypatch.setattr(vault, "seal", delayed)
    payload = {
        "sample": base64.b64encode(draw()).decode(),
        "alias": "ceroju",
        "phrase": "synthetic password 890",
    }
    with cf.ThreadPoolExecutor(1) as pool:
        future = pool.submit(vault.apply, ws, "face:1", version, "enroll", payload)
        assert started.wait(5)
        vault.revision(ws, "face:1", True)
        proceed.set()
        assert future.exception().status_code == 409
    with vault.ledger(ws) as db:
        assert db.execute(
            "SELECT envelope FROM volunteers WHERE slot='face:1'"
        ).fetchone() == (None,)
