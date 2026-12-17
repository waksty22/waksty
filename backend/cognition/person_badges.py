"""Voluntary, supervised pseudonym recognition in a separate offline store.

A badge proves possession only. No biometrics, external provider, personal
memory write, or automatic authorization. Callers own the transaction.
"""
import hashlib
import re
import secrets
import sqlite3
import unicodedata


def initialize(db: sqlite3.Connection) -> None:
    if not isinstance(db, sqlite3.Connection):
        raise TypeError("SQLite local uniquement.")
    db.execute("""CREATE TABLE participant_badges (
        owner TEXT NOT NULL, fingerprint BLOB NOT NULL,
        alias TEXT, alias_key TEXT, revision INTEGER NOT NULL DEFAULT 1,
        UNIQUE (owner, alias_key), PRIMARY KEY (owner, fingerprint),
        CHECK ((revision=0 AND alias IS NULL AND alias_key IS NULL)
            OR (revision>0 AND alias IS NOT NULL AND alias_key IS NOT NULL))
    )""")


def _owner(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9._:-]{1,80}", value):
        raise ValueError("Identifiant de session invalide.")
    return value


def _fingerprint(badge):
    if not isinstance(badge, str) or not re.fullmatch("[0-9a-f]{32}", badge):
        raise ValueError("Format du badge invalide.")
    return hashlib.sha256(badge.encode("ascii")).digest()


def _require_approval(participant_agrees, supervisor_approved):
    if participant_agrees is not True or supervisor_approved is not True:
        raise ValueError("Consentement et supervision explicites requis.")


def _alias(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 64:
        raise ValueError("Pseudonyme invalide.")
    name = unicodedata.normalize("NFC", value)
    if not re.fullmatch(r"[^\W_]+(?:[ -][^\W_]+)*", name):
        raise ValueError("Pseudonyme invalide.")
    return name


def enroll(db, owner, alias, *, participant_agrees, supervisor_approved):
    _require_approval(participant_agrees, supervisor_approved)
    name = _alias(alias)
    badge = secrets.token_hex(16)
    db.execute("""INSERT INTO participant_badges(owner,fingerprint,alias,alias_key)
                  VALUES (?,?,?,?)""", (_owner(owner), _fingerprint(badge), name, name.casefold()))
    return badge


def candidate(db, owner, badge, *, participant_agrees, supervisor_approved):
    _require_approval(participant_agrees, supervisor_approved)
    row = db.execute("""SELECT alias, revision, alias_key FROM participant_badges
                        WHERE owner=? AND fingerprint=? AND revision>0""",
                     (_owner(owner), _fingerprint(badge))).fetchone()
    if not row or type(row[1]) is not int or _alias(row[0]).casefold() != row[2]:
        return None
    return {"alias": row[0], "revision": row[1]}


def confirm(db, owner, badge, proposed, *, participant_confirms, supervisor_confirms):
    """Check current consent again after the two human decisions, without caching."""
    current = candidate(db, owner, badge, participant_agrees=participant_confirms,
                        supervisor_approved=supervisor_confirms)
    if not current or proposed != current:
        return None
    return current["alias"]


def correct(db, owner, badge, revision, alias, *, participant_agrees, supervisor_approved):
    _require_approval(participant_agrees, supervisor_approved)
    name = _alias(alias)
    if type(revision) is not int or not 1 <= revision < 2**63 - 1:
        raise ValueError("Révision invalide.")
    changed = db.execute("""UPDATE participant_badges SET alias=?, alias_key=?, revision=revision+1
                            WHERE owner=? AND fingerprint=? AND revision=?""",
                         (name, name.casefold(), _owner(owner), _fingerprint(badge), revision))
    return changed.rowcount == 1


def revoke(db, owner, badge):
    """Revoke without any supervisor approval. A tombstone prevents reissue."""
    changed = db.execute("""UPDATE participant_badges SET alias=NULL, alias_key=NULL, revision=0
                            WHERE owner=? AND fingerprint=? AND revision>0""",
                         (_owner(owner), _fingerprint(badge)))
    return changed.rowcount == 1
