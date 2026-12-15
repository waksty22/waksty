"""Reuse one idle Turso handle during a synchronous phase of a Live turn."""
from __future__ import annotations

from contextlib import contextmanager, suppress
from contextvars import ContextVar
from typing import Any, Callable, Iterator

from storage.connection_factory import ClosingConnection, StorageSettings


class _Phase:
    idle: Any = None
    settings: StorageSettings | None = None
    closed = False


_phase: ContextVar[_Phase | None] = ContextVar("live_database_phase", default=None)


@contextmanager
def live_database_phase() -> Iterator[None]:
    """Bound reuse to one synchronous block. Never span an await or spawn a task."""
    phase = _Phase()
    token = _phase.set(phase)
    try:
        yield
    except BaseException:
        if phase.idle is not None:
            with suppress(Exception):
                phase.idle.close()
        raise
    else:
        if phase.idle is not None:
            phase.idle.close()
    finally:
        phase.closed = True
        phase.idle = None
        phase.settings = None
        _phase.reset(token)


def scoped_connection(settings: StorageSettings, open_connection: Callable) -> Any:
    phase = _phase.get()
    if phase is None or phase.closed or settings.backend != "turso":
        return ClosingConnection(open_connection(settings))
    return _borrow(phase, settings, open_connection)


@contextmanager
def _borrow(phase: _Phase, settings: StorageSettings, open_connection: Callable) -> Iterator[Any]:
    # Remove the handle from the slot while leased. A nested request must
    # never see or commit its caller's pending writes.
    if phase.idle is not None and phase.settings == settings:
        db, phase.idle = phase.idle, None
    else:
        db = open_connection(settings)
    try:
        # Keep the original adapter's commit/rollback for EVERY with block.
        with db:
            yield db
        reusable = not db.in_transaction
    except BaseException:
        # A retry (including shared-brain transport recovery) must reopen.
        with suppress(Exception):
            db.close()
        raise
    if reusable and not phase.closed and phase.idle is None:
        phase.idle, phase.settings = db, settings
    else:
        db.close()
