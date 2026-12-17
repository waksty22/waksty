"""Offline, opt-in observation session for G4; never an acceptance certificate.

The human must use the same new local test directory over actual calendar
weeks. No provider, production data, credentials, robot, or artificial clock.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import sys
import uuid

BACKEND = Path(__file__).resolve().parents[1]
OWNER = "g4-test-observer"
DB_NAME = "g4-observation.sqlite3"
MARKER = "g4-session.json"


def _regular_file(path: Path) -> bool:
    return not path.is_symlink() and path.is_file() and path.stat().st_nlink == 1


def _readonly(path: Path):
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def require_session(directory: Path) -> Path:
    marker, db_path = directory / MARKER, directory / DB_NAME
    if directory.is_symlink() or not _regular_file(marker) or not _regular_file(db_path):
        raise ValueError("Répertoire de recette G4 dédié absent ou non sûr. Ne pas utiliser une base existante.")
    for suffix in ("-journal", "-wal", "-shm"):
        sidecar = Path(str(db_path) + suffix)
        if sidecar.exists() or sidecar.is_symlink():
            if not _regular_file(sidecar):
                raise ValueError("Fichier annexe SQLite non sûr.")
    data = json.loads(marker.read_text(encoding="utf-8"))
    token = data.get("session_id")
    if data.get("kind") != "chappie-g4-observation-v1" or not isinstance(token, str):
        raise ValueError("Marqueur de recette G4 invalide.")
    with closing(_readonly(db_path)) as db:
        row = db.execute("SELECT session_id FROM g4_observation_session WHERE singleton=1").fetchone()
        if row is None or row[0] != token:
            raise ValueError("La base n'appartient pas à cette recette G4.")
    return db_path


def _assert_local_runtime():
    if any(os.getenv(key) for key in ("RENDER_SERVICE_ID", "RENDER_INSTANCE_ID", "RENDER_EXTERNAL_URL")) or os.getenv("RENDER", "").lower() == "true":
        raise ValueError("Recette réservée à une machine locale hors Render.")


def _offline_engine(directory: Path):
    # These settings are process-local; existing .env and deployment secrets
    # must not be loaded even on a developer machine. No FastAPI startup.
    _assert_local_runtime()
    if "server" in sys.modules:
        raise RuntimeError("Démarrer un nouveau processus dédié à cette recette.")
    os.environ.update({
        "CHAPPIE_STORAGE_BACKEND": "sqlite", "CHAPPIE_SQLITE_PATH": str(directory / DB_NAME),
        "CHAPPIE_DATA_DIR": str(directory), "CHAPPIE_OWNER_ID": OWNER,
        "TURSO_DATABASE_URL": "", "TURSO_AUTH_TOKEN": "", "GEMINI_API_KEY": "",
        "CHAPPIE_API_TOKEN": "", "CHAPPIE_ALLOW_TURSO_MIGRATION": "0",
    })
    import dotenv
    dotenv.load_dotenv = lambda *args, **kwargs: False
    sys.path.insert(0, str(BACKEND))
    import server
    if server.DB_PATH != directory / DB_NAME or server.CHAPPIE_OWNER_ID != OWNER:
        raise RuntimeError("La recette n'utilise pas sa base locale dédiée.")
    return server


def initialize(directory: Path) -> None:
    # Never adopt an existing directory or database, including a symlink.
    _assert_local_runtime()
    directory.mkdir(mode=0o700, exist_ok=False)
    server = _offline_engine(directory)
    server.init_db()
    server.ensure_user_state_initialized(OWNER)
    token = uuid.uuid4().hex
    with server.db_connection() as db:
        db.execute("CREATE TABLE g4_observation_session (singleton INTEGER PRIMARY KEY CHECK(singleton=1), session_id TEXT NOT NULL)")
        db.execute("INSERT INTO g4_observation_session VALUES(1,?)", (token,))
        db.commit()
    (directory / MARKER).write_text(json.dumps({"kind": "chappie-g4-observation-v1", "session_id": token}), encoding="utf-8")


def report(directory: Path) -> dict:
    sys.path.insert(0, str(BACKEND))
    from cognition.development import suggested_initiative
    db_path = require_session(directory)
    with closing(_readonly(db_path)) as db:
        result = suggested_initiative(db, OWNER)
    # A program cannot establish that the operator actually observed the
    # scenario; never emit a human validation/certificate, even after 28 days.
    return {"observed_at_utc": datetime.now(timezone.utc).isoformat(),
            "human_acceptance_verified": False, **result}


def progress(directory: Path) -> dict:
    """Shareable counts and next check, never the topic, prompt or raw identifiers."""
    result = report(directory)
    trend = result["longitudinal_disposition"]
    missing = max(0, trend["minimum_observed_days"] - trend["observed_days"])
    span_gap = max(0, trend["minimum_span_days"] - trend["span_days"])
    if not trend["observed_days"]:
        action = "Commencer une observation réelle."
    elif trend["idle_days"] > trend["maximum_idle_days"]:
        action = "Reprendre les observations. La dernière mesure est trop ancienne."
    elif missing or span_gap:
        action = "Poursuivre les séances à des dates UTC distinctes dans la fenêtre glissante."
    else:
        action = "Vérifier la reprise et noter l’adaptation au changement de contexte avec un observateur."
    return {
        "observed_at_utc": result["observed_at_utc"],
        "observed_days": trend["observed_days"], "span_days": trend["span_days"],
        "missing_observed_days": missing, "missing_span_days": span_gap,
        "idle_days": trend["idle_days"], "window_days": trend["window_days"],
        "recent": result["disposition"]["tendency"], "long_term": trend["tendency"],
        "initiative_basis": result["initiative_basis"], "question_proposed": result["question"] is not None,
        "next_check": action, "human_acceptance_verified": False,
    }


def observe(directory: Path) -> dict:
    require_session(directory)
    message = input("Interaction réelle et non personnelle (texte) : ").strip()
    if not message or len(message) > 2000:
        raise ValueError("Saisir une interaction de 1 à 2000 caractères.")
    topic = input("Observation réelle (sujet, facultatif) : ").strip()
    outcome = input("Résultat observé : ").strip() if topic else ""
    if len(topic) > 200 or (topic and (not outcome or len(outcome) > 200)):
        raise ValueError("Observation et résultat doivent être non vides et au plus 200 caractères.")
    server = _offline_engine(directory)
    from cognition.development import record_affective_snapshot
    from learning.causal_learning import record_observation
    state = server.update_emotions_once(OWNER, message)
    with server.db_connection() as db:
        snapshot = record_affective_snapshot(db, OWNER, state, source="offline_g4_observation", event_label="interaction saisie")
        db.commit()
        if topic:
            record_observation(db, OWNER, topic, outcome, evidence="Observation saisie par l'opérateur de recette")
    return {"snapshot_id": snapshot["id"], "state": snapshot["state"], **report(directory)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("init", "observe", "report", "progress"))
    parser.add_argument("directory", type=Path, help="Nouveau répertoire dédié, jamais une base Chappie existante")
    args = parser.parse_args()
    _assert_local_runtime()
    directory = args.directory.expanduser().absolute()
    if directory.is_symlink():
        parser.error("Répertoire symbolique refusé.")
    directory = directory.resolve()
    if args.action == "init":
        initialize(directory)
        print("Recette locale créée ; relancer observe avec ce même répertoire à chaque séance.")
    elif args.action == "progress":
        print(json.dumps(progress(directory), ensure_ascii=False, indent=2))
    elif args.action == "observe":
        print(json.dumps(observe(directory), ensure_ascii=False, indent=2))
    else:
        print(json.dumps(report(directory), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
