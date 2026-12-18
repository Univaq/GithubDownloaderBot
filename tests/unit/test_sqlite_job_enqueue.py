import asyncio
from types import SimpleNamespace

import aiosqlite
import pytest

import repositories.database as database_bootstrap
import repositories.database_connection as database_connection
from github_bot.domain.entities.enqueue_result import EnqueueRejection, EnqueueResult
from github_bot.infrastructure.database.sqlite_job_repository import SQLiteJobRepository


async def make_database(tmp_path, monkeypatch):
    database = tmp_path / "jobs.db"
    monkeypatch.setattr(database_connection, "settings", SimpleNamespace(database_path=database))
    await database_bootstrap.initialize_database()
    return database


async def insert_selection(database, selection_id="valid", user_id=7):
    async with aiosqlite.connect(database) as db:
        await db.execute(
            """
            INSERT INTO selections
                (id, user_id, chat_id, download_url, file_name, job_type)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (selection_id, user_id, user_id * 10, "https://github.com/a/b.zip", "b.zip", "source"),
        )
        await db.commit()


@pytest.mark.asyncio
async def test_enqueue_selection_uses_production_schema_and_consumes_selection(tmp_path, monkeypatch):
    database = await make_database(tmp_path, monkeypatch)
    await insert_selection(database)

    repository = SQLiteJobRepository(database)
    result = await repository.enqueue_selection(
        "valid", 7, 101, 70, max_queue_size=10, max_active_per_user=5
    )

    assert result == EnqueueResult.queued(1)
    async with aiosqlite.connect(database) as db:
        job = await (await db.execute(
            "SELECT user_id, chat_id, repo_url, job_type, file_name, queue_message_id, queue_chat_id "
            "FROM jobs WHERE id = ?", (result.job_id,)
        )).fetchone()
        remaining = await (await db.execute(
            "SELECT COUNT(*) FROM selections WHERE id = 'valid'"
        )).fetchone()
    assert job == (7, 70, "https://github.com/a/b.zip", "source", "b.zip", 101, 70)
    assert remaining[0] == 0


@pytest.mark.asyncio
async def test_enqueue_selection_rejects_other_users_selection(tmp_path, monkeypatch):
    database = await make_database(tmp_path, monkeypatch)
    await insert_selection(database, "owned", 7)

    repository = SQLiteJobRepository(database)
    result = await repository.enqueue_selection(
        "owned", 8, None, None, max_queue_size=10, max_active_per_user=5
    )

    assert result == EnqueueResult.rejected(EnqueueRejection.INVALID_SELECTION)


@pytest.mark.asyncio
async def test_enqueue_selection_rejects_full_queue_without_consuming_selection(tmp_path, monkeypatch):
    database = await make_database(tmp_path, monkeypatch)
    await insert_selection(database)

    async with aiosqlite.connect(database) as db:
        await db.execute(
            "INSERT INTO jobs (user_id, chat_id, repo_url, status) VALUES (7, 70, 'queued', 'queued')"
        )
        await db.commit()

    repository = SQLiteJobRepository(database)
    result = await repository.enqueue_selection(
        "valid", 7, None, None, max_queue_size=1, max_active_per_user=5
    )
    assert result == EnqueueResult.rejected(EnqueueRejection.GLOBAL_QUEUE_FULL)

    async with aiosqlite.connect(database) as db:
        remaining = await (await db.execute(
            "SELECT COUNT(*) FROM selections WHERE id = 'valid'"
        )).fetchone()
    assert remaining[0] == 1



@pytest.mark.asyncio
async def test_concurrent_enqueues_never_exceed_global_queue_limit(tmp_path, monkeypatch):
    database = await make_database(tmp_path, monkeypatch)
    await insert_selection(database, "first", 7)
    await insert_selection(database, "second", 8)

    repository = SQLiteJobRepository(database)
    results = await asyncio.gather(
        *(
            repository.enqueue_selection(
                selection_id,
                user_id,
                None,
                None,
                max_queue_size=1,
                max_active_per_user=5,
            )
            for selection_id, user_id in (("first", 7), ("second", 8))
        )
    )

    assert sum(result.accepted for result in results) == 1
    assert sum(
        result.rejection is EnqueueRejection.GLOBAL_QUEUE_FULL
        for result in results
    ) == 1

    async with aiosqlite.connect(database) as db:
        queued = await (
            await db.execute("SELECT COUNT(*) FROM jobs WHERE status = 'queued'")
        ).fetchone()
    assert queued[0] == 1
