"""Per-call SQLite wall times, with no SQL text, arguments or thread-global counters."""

from contextvars import ContextVar
from time import perf_counter
import sqlite3

_stages = ContextVar("recipe_stages", default=None)
_current = ContextVar("recipe_timing", default=None)


def measure(metrics, prefix, function, *args, **kwargs):
    totals = {"read": 0.0, "write": 0.0, "transaction": 0.0}
    stages = {}
    marker = _stages.set(stages)
    token = _current.set(totals)
    started = perf_counter()
    try:
        return function(*args, **kwargs)
    finally:
        elapsed = perf_counter() - started
        _current.reset(token)
        _stages.reset(marker)
        for stage, seconds in stages.items():
            metrics[prefix + stage + "_ms"] = round(seconds * 1000, 3)
        for stage, seconds in totals.items():
            metrics[prefix + stage + "_ms"] = round(seconds * 1000, 3)
        # Includes Python orchestration and waits outside the instrumented SQL.
        metrics[prefix + "non_sql_ms"] = round(
            max(0, elapsed - sum(totals.values())) * 1000, 3
        )


def _time(stage, function, *args):
    totals = _current.get()
    if totals is None:
        return function(*args)
    started = perf_counter()
    try:
        return function(*args)
    finally:
        totals[stage] += perf_counter() - started


class Cursor(sqlite3.Cursor):
    def execute(self, sql, parameters=(), /):
        keyword = sql.lstrip().split(None, 1)[0].upper() if sql.strip() else ""
        stage = (
            "read"
            if keyword in {"SELECT", "WITH", "PRAGMA", "EXPLAIN"}
            else "transaction"
            if keyword in {"BEGIN", "COMMIT", "ROLLBACK", "SAVEPOINT", "RELEASE"}
            else "write"
        )
        return _time(stage, super().execute, sql, parameters)

    def fetchone(self):
        return _time("read", super().fetchone)

    def fetchall(self):
        return _time("read", super().fetchall)

    def __next__(self):
        return _time("read", super().__next__)


class Connection(sqlite3.Connection):
    def execute(self, sql, parameters=(), /):
        return self.cursor(Cursor).execute(sql, parameters)

    def executemany(self, sql, parameters, /):
        return _time("write", super().executemany, sql, parameters)

    def executescript(self, script, /):
        return _time("write", super().executescript, script)

    def commit(self):
        return _time("transaction", super().commit)

    def rollback(self):
        return _time("transaction", super().rollback)

    def __exit__(self, *exc):
        return _time("transaction", super().__exit__, *exc)


def connection_factory():
    return Connection if _current.get() is not None else sqlite3.Connection


def timed_stage(name, function, *args):
    # Inclusive timings (may include SQL). Never add them to non_sql.
    stages = _stages.get()
    if stages is None:
        return function(*args)
    start = perf_counter()
    try:
        return function(*args)
    finally:
        stages[name] = stages.get(name, 0) + perf_counter() - start
