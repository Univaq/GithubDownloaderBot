import asyncio
from types import SimpleNamespace

import aiosqlite
import pytest

import repositories.database_connection as database_connection
from repositories.database import initialize_database


def use_database_path(monkeypatch, path):
    monkeypatch.setattr(
        database_connection,
        "settings",
        SimpleNamespace(database_path=path),
    )


@pytest.mark.asyncio
async def test_concurrent_initialization_applies_legacy_migrations_once(
    tmp_path, monkeypatch
):
    database_path = tmp_path / "legacy.db"
    use_database_path(monkeypatch, database_path)

    async with aiosqlite.connect(database_path) as db:
        await db.execute(
            """
            CREATE TABLE jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                chat_id INTEGER NOT NULL,
                repo_url TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'queued',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        await db.execute(
            """
            INSERT INTO jobs (user_id, chat_id, repo_url, status)
            VALUES (1, 1, 'https://github.com/example/repo', 'running')
            """
        )
        await db.commit()

    await asyncio.gather(initialize_database(), initialize_database())

    async with aiosqlite.connect(database_path) as db:
        cursor = await db.execute("PRAGMA table_info(jobs)")
        columns = {row[1] for row in await cursor.fetchall()}
        assert {
            "job_type", "file_name", "updated_at", "error",
            "queue_message_id", "queue_chat_id",
        }.issubset(columns)

        cursor = await db.execute("SELECT status, error FROM jobs WHERE id = 1")
        status, error = await cursor.fetchone()

    assert status == "failed"
    assert error == "Legacy job interrupted during upgrade; delivery outcome unknown"


@pytest.mark.asyncio
async def test_concurrent_initialization_creates_fresh_schema(
    tmp_path, monkeypatch
):
    database_path = tmp_path / "fresh.db"
    use_database_path(monkeypatch, database_path)

    await asyncio.gather(
        initialize_database(),
        initialize_database(),
        initialize_database(),
    )

    async with aiosqlite.connect(database_path) as db:
        cursor = await db.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )
        tables = {row[0] for row in await cursor.fetchall()}

    assert {
        "jobs", "selections", "favorites", "search_history",
        "search_rate_limits",
    }.issubset(tables)


@pytest.mark.asyncio
async def test_job_queue_index_matches_claim_order(tmp_path, monkeypatch):
    database_path = tmp_path / "indexes.db"
    use_database_path(monkeypatch, database_path)
    await initialize_database()

    async with aiosqlite.connect(database_path) as db:
        cursor = await db.execute(
            """
            EXPLAIN QUERY PLAN
            SELECT * FROM jobs
            WHERE status = 'queued'
            ORDER BY id
            LIMIT 1
            """
        )
        plan = " ".join(str(row) for row in await cursor.fetchall())
        cursor = await db.execute(
            "SELECT name FROM sqlite_master WHERE type = 'index'"
        )
        indexes = {row[0] for row in await cursor.fetchall()}

    assert "idx_jobs_status_id" in indexes
    assert "idx_jobs_status_created" not in indexes
    assert "idx_jobs_status_id" in plan


@pytest.mark.asyncio
async def test_per_user_active_job_count_uses_composite_index(tmp_path, monkeypatch):
    database_path = tmp_path / "user-status-index.db"
    use_database_path(monkeypatch, database_path)
    await initialize_database()

    async with aiosqlite.connect(database_path) as db:
        cursor = await db.execute(
            """
            EXPLAIN QUERY PLAN
            SELECT COUNT(*) FROM jobs
            WHERE user_id = ? AND status IN ('queued', 'running', 'delivering')
            """,
            (42,),
        )
        plan = " ".join(str(row) for row in await cursor.fetchall())
        cursor = await db.execute(
            "SELECT name FROM sqlite_master WHERE type = 'index'"
        )
        indexes = {row[0] for row in await cursor.fetchall()}

    assert "idx_jobs_user_status" in indexes
    assert "idx_jobs_user_status" in plan



@pytest.mark.asyncio
async def test_startup_retention_prunes_old_terminal_jobs_and_expired_selections(
    tmp_path, monkeypatch
):
    database_path = tmp_path / "retention.db"
    use_database_path(monkeypatch, database_path)
    await initialize_database()

    async with aiosqlite.connect(database_path) as db:
        await db.executemany(
            """
            INSERT INTO jobs (
                user_id, chat_id, repo_url, status, updated_at
            )
            VALUES (1, 1, ?, ?, ?)
            """,
            [
                ("https://github.com/example/old-complete", "completed", "2000-01-01 00:00:00"),
                ("https://github.com/example/old-failed", "failed", "2000-01-01 00:00:00"),
                ("https://github.com/example/recent", "completed", "2099-01-01 00:00:00"),
                ("https://github.com/example/queued", "queued", "2000-01-01 00:00:00"),
                ("https://github.com/example/running", "running", "2000-01-01 00:00:00"),
                ("https://github.com/example/delivering", "delivering", "2000-01-01 00:00:00"),
            ],
        )
        await db.executemany(
            """
            INSERT INTO selections (
                id, user_id, chat_id, download_url, file_name, job_type, created_at
            )
            VALUES (?, 1, 1, 'https://github.com/example/repo', 'repo.zip',
                    'source', ?)
            """,
            [
                ("expired", "2000-01-01 00:00:00"),
                ("fresh", "2099-01-01 00:00:00"),
            ],
        )
        await db.commit()

    await initialize_database()

    async with aiosqlite.connect(database_path) as db:
        cursor = await db.execute("SELECT repo_url, status FROM jobs")
        jobs = {(row[0].rsplit("/", 1)[-1], row[1]) for row in await cursor.fetchall()}
        cursor = await db.execute("SELECT id FROM selections")
        selections = {row[0] for row in await cursor.fetchall()}

    assert jobs == {
        ("recent", "completed"),
        ("queued", "queued"),
        ("running", "queued"),
        ("delivering", "failed"),
    }
    assert selections == {"fresh"}

    async with aiosqlite.connect(database_path) as db:
        cursor = await db.execute(
            "SELECT name FROM sqlite_master WHERE type = 'index'"
        )
        indexes = {row[0] for row in await cursor.fetchall()}
    assert "idx_jobs_terminal_updated" in indexes



@pytest.mark.asyncio
async def test_startup_requeues_downloads_but_quarantines_ambiguous_deliveries(
    tmp_path, monkeypatch
):
    database_path = tmp_path / "recovery.db"
    use_database_path(monkeypatch, database_path)
    await initialize_database()

    async with aiosqlite.connect(database_path) as db:
        await db.executemany(
            """
            INSERT INTO jobs (user_id, chat_id, repo_url, status)
            VALUES (1, 1, ?, ?)
            """,
            [
                ("https://github.com/example/pre-delivery", "running"),
                ("https://github.com/example/in-delivery", "delivering"),
            ],
        )
        await db.commit()

    await initialize_database()

    async with aiosqlite.connect(database_path) as db:
        cursor = await db.execute(
            "SELECT repo_url, status, error FROM jobs ORDER BY id"
        )
        jobs = await cursor.fetchall()

    assert jobs[0][1:] == ("queued", None)
    assert jobs[1][1] == "failed"
    assert jobs[1][2] == (
        "Delivery outcome unknown after restart; automatic retry prevented"
    )
