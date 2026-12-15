"""Atomic learning writes across SQLite and remote libSQL sessions."""
from contextlib import contextmanager
import sqlite3
import uuid


@contextmanager
def learning_transaction(db: sqlite3.Connection):
    """Use a nested local savepoint or join the caller's remote transaction."""
    remote_only = bool(
        getattr(db, "supports_remote_transactions_only", False)
    )
    owns_transaction = remote_only and not bool(
        getattr(db, "in_transaction", False)
    )
    savepoint = f"learning_{uuid.uuid4().hex}"
    if remote_only:
        if owns_transaction:
            db.execute("BEGIN")
    else:
        db.execute(f"SAVEPOINT {savepoint}")
    try:
        yield
        if remote_only and owns_transaction:
            db.commit()
        elif not remote_only:
            db.execute(f"RELEASE SAVEPOINT {savepoint}")
    except BaseException:
        if remote_only:
            if owns_transaction:
                try:
                    db.rollback()
                except Exception:
                    pass
            # If the caller owns the remote transaction, its context manager
            # remains responsible for rolling it back.
        else:
            db.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
            db.execute(f"RELEASE SAVEPOINT {savepoint}")
        raise
