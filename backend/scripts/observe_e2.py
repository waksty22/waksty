"""Dedicated offline E2 exercise. Never use a real name or an existing database."""
import argparse
from contextlib import closing
from getpass import getpass
import os
from pathlib import Path
import sqlite3
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cognition import person_badges as badges

DB = "e2-exercise.sqlite"
APP_ID = 0x45324247


def open_exercise(directory, *, create=False):
    if any(os.getenv(key) for key in ("RENDER", "RENDER_SERVICE_ID", "RENDER_INSTANCE_ID")):
        raise ValueError("Exercice local uniquement.")
    path = directory / DB
    if create:
        directory.mkdir(mode=0o700, exist_ok=False)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute(f"PRAGMA application_id={APP_ID}")
            db.execute("CREATE TABLE exercise (owner TEXT NOT NULL)")
            db.execute("INSERT INTO exercise VALUES (?)", (uuid.uuid4().hex,))
            badges.initialize(db)
    if directory.is_symlink() or path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError("Répertoire de recette E2 dédié requis.")
    for suffix in ("-journal", "-wal", "-shm"):
        other = path.with_name(DB + suffix)
        if other.is_symlink() or (other.exists() and (not other.is_file() or other.stat().st_nlink != 1)):
            raise ValueError("Fichier annexe non sûr.")
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        if db.execute("PRAGMA application_id").fetchone()[0] != APP_ID:
            raise ValueError("Base étrangère.")
        db.execute("PRAGMA secure_delete=ON")
        (row,) = db.execute("SELECT owner FROM exercise LIMIT 2").fetchall()
        return db, row[0]
    except Exception:
        db.close()
        raise


def agree(purpose):
    for role in ("Participant", "Superviseur"):
        if input(f"{role}, accord pour {purpose} ? Taper OUI pour accepter. ") != "OUI":
            raise ValueError("Accord absent.")
    return True


def exercise(db, owner, action):
    if action == "init":
        print("Espace E2 créé. Ne saisir aucune identité réelle.")
        return
    if action == "revoke":
        badge = getpass("Badge à révoquer sans accord du superviseur : ")
        with db:
            badges.revoke(db, owner, badge)
        print("Ce badge est inactif dans cette session.")
        return
    print("Pseudonyme local et empreinte du badge. Révocation possible à tout moment avec le badge.")
    approved = agree({"enroll": "enregistrer un pseudonyme", "identify": "proposer un pseudonyme",
                      "correct": "corriger le pseudonyme"}[action])
    approvals = dict(participant_agrees=approved, supervisor_approved=approved)
    if action == "enroll":
        alias = input("Pseudonyme fictif : ")
        with db:
            badge = badges.enroll(db, owner, alias, **approvals)
        print("Badge privé à conserver hors du dépôt pour présentation et révocation", badge)
        return
    badge = getpass("Badge présenté volontairement : ")
    proposed = badges.candidate(db, owner, badge, **approvals)
    if not proposed:
        print("Inconnu ou consentement retiré.")
        return
    print("Pseudonyme proposé", proposed["alias"])
    if action == "correct":
        alias = input("Nouveau pseudonyme fictif : ")
        with db:
            updated = badges.correct(db, owner, badge, proposed["revision"], alias, **approvals)
        print("Correction enregistrée." if updated else "Proposition périmée.")
        return
    confirmed = agree("confirmer ce rapprochement")
    result = badges.confirm(db, owner, badge, proposed, participant_confirms=confirmed,
                            supervisor_confirms=confirmed)
    print("Rapprochement confirmé pour cette présentation." if result else "Proposition périmée.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("init", "enroll", "identify", "correct", "revoke"))
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    if args.action != "init" and not (sys.stdin.isatty() and sys.stdout.isatty()):
        parser.error("Utiliser un terminal privé sans redirection.")
    try:
        db, owner = open_exercise(args.directory, create=args.action == "init")
        with closing(db):
            exercise(db, owner, args.action)
    except (ValueError, sqlite3.Error, OSError, EOFError):
        parser.exit(1, "Opération refusée. Vérifier les accords, le badge, le dossier et le pseudonyme unique.\n")


if __name__ == "__main__":
    main()
