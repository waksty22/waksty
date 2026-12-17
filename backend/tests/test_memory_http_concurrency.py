"""Drive actual ASGI routes and hold the slow resource until another request runs."""
import asyncio
import threading

import httpx
import pytest

import server


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "DB_PATH", tmp_path / "test.sqlite")
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.setattr(server, "CHAPPIE_OWNER_ID", "creator")
    monkeypatch.setattr(server, "CHAPPIE_API_TOKEN", "test-token")
    monkeypatch.setattr(server, "_rate_buckets", {})
    monkeypatch.setenv("BACKUP_ENCRYPTION_KEY", "synthetic-only-for-test")
    server.init_db()
    with server.db_connection() as db:
        db.execute("""INSERT INTO conversations(user_id, role, content, created_at)
                      VALUES ('creator','user','tulipe','2026-03-01T10:00:00Z')""")
        db.commit()


def session():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app),
                             base_url="http://test", headers={"Authorization": "Bearer test-token"})


@pytest.mark.parametrize("method,path,operation", [
    ("GET", "/api/memory/summary", "get_latest_summary"),
    ("GET", "/api/autobiography/search?query=tulipe", "sync_autobiographical_events"),
    ("GET", "/api/autobiography/timeline", "sync_autobiographical_events"),
    ("GET", "/api/autobiography/stats", "sync_autobiographical_events"),
    ("POST", "/api/memory/consolidate", "consolidate_conversation"),
    ("GET", "/api/cognition/shared-brain", "get_shared_brain_snapshot"),
])
def test_slow_storage_cannot_freeze_event_loop(isolated, monkeypatch, method, path, operation):
    original = getattr(server, operation)
    main = threading.get_ident()
    started = threading.Event()
    release = threading.Event()

    def hold(*args, **kwargs):
        started.set()
        assert threading.get_ident() != main, "storage work on event loop"
        assert release.wait(5)
        return original(*args, **kwargs)

    monkeypatch.setattr(server, operation, hold)

    async def scenario():
        async with session() as client:
            pending = asyncio.create_task(client.request(method, path))
            try:
                entered = await asyncio.to_thread(started.wait, 2)
                if pending.done():
                    await pending
                assert entered
                assert (await asyncio.wait_for(client.get("/health"), 2)).status_code == 200
                assert not pending.done()
            finally:
                release.set()
            result = await pending
            assert result.status_code == 200
            if "search" in path:
                assert result.json()["results"][0]["content"] == "tulipe"
            if "consolidate" in path:
                assert result.json()["consolidation"]["created"]
                assert not (await client.post(path)).json()["consolidation"]["created"]

    asyncio.run(scenario())


def test_http_backup_is_exclusive_and_releases_worker_on_failure(isolated, monkeypatch):
    original = server._create_storage_local_backup
    started, release = threading.Event(), threading.Event()
    main = threading.get_ident()

    def hold():
        started.set()
        assert threading.get_ident() != main
        assert release.wait(5)
        raise server.HTTPException(status_code=503, detail="simulated failure")

    monkeypatch.setattr(server, "_create_storage_local_backup", hold)
    monkeypatch.setattr(server, "_create_turso_backup", lambda: pytest.fail("unexpected remote call"))

    async def scenario():
        async with session() as client:
            path = "/api/storage/local-backup"
            first = asyncio.create_task(client.get(path))
            try:
                assert await asyncio.to_thread(started.wait, 2)
                assert (await client.get("/health")).status_code == 200
                assert (await client.get("/api/turso/backup")).status_code == 409
                assert (await client.get(path, headers={"Authorization": ""})).status_code == 401
            finally:
                release.set()
            assert (await first).status_code == 503
            monkeypatch.setattr(server, "_create_storage_local_backup", original)
            retried = await client.get(path)
            assert retried.status_code == 200 and retried.content.startswith(b"CHAPPIE-BACKUP-V1")
            assert retried.headers["cache-control"] == "no-store"

    asyncio.run(scenario())
