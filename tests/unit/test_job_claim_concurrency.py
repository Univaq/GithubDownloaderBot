import asyncio
import threading
from contextlib import asynccontextmanager

import aiosqlite
import pytest

from types import SimpleNamespace

import repositories.database_connection as database_connection
from github_bot.domain.entities.download_job import JobStatus
from github_bot.infrastructure.database.connection import SQLiteConnectionFactory
from github_bot.infrastructure.database.sqlite_job_repository import SQLiteJobRepository
from repositories.database import initialize_database


@pytest.mark.asyncio
async def test_concurrent_workers_claim_each_job_at_most_once(tmp_path, monkeypatch):
    database_path = tmp_path / "claims.db"
    monkeypatch.setattr(
        database_connection,
        "settings",
        SimpleNamespace(database_path=database_path),
    )
    await initialize_database()

    async with aiosqlite.connect(database_path) as db:
        await db.executemany(
            """
            INSERT INTO jobs (user_id, chat_id, repo_url, status)
            VALUES (?, ?, ?, 'queued')
            """,
            [
                (user_id, user_id, f"https://github.com/example/repo-{user_id}.zip")
                for user_id in range(1, 11)
            ],
        )
        await db.commit()

    repository = SQLiteJobRepository(database_path)
    claims = await asyncio.gather(
        *(repository.claim_next() for _ in range(15))
    )

    claimed_ids = [job.id for job in claims if job is not None]
    assert len(claimed_ids) == 10
    assert len(set(claimed_ids)) == 10
    assert await repository.claim_next() is None

    async with aiosqlite.connect(database_path) as db:
        cursor = await db.execute(
            "SELECT COUNT(*) FROM jobs WHERE status = 'running'"
        )
        running_count = (await cursor.fetchone())[0]

    assert running_count == 10



@pytest.mark.asyncio
async def test_claim_skips_users_with_an_active_job_to_preserve_fairness(
    tmp_path, monkeypatch
):
    database_path = tmp_path / "fair-claims.db"
    monkeypatch.setattr(
        database_connection,
        "settings",
        SimpleNamespace(database_path=database_path),
    )
    await initialize_database()

    async with aiosqlite.connect(database_path) as db:
        await db.executemany(
            """
            INSERT INTO jobs (user_id, chat_id, repo_url, status)
            VALUES (?, ?, ?, 'queued')
            """,
            [
                (1, 10, "https://github.com/example/user-1-first.zip"),
                (1, 10, "https://github.com/example/user-1-second.zip"),
                (2, 20, "https://github.com/example/user-2-first.zip"),
            ],
        )
        await db.commit()

    repository = SQLiteJobRepository(database_path)

    first = await repository.claim_next()
    second = await repository.claim_next()

    assert first is not None and first.user_id == 1
    assert second is not None and second.user_id == 2

    assert await repository.set_status(
        first.id,
        JobStatus.COMPLETED,
        expected_status=JobStatus.RUNNING,
    )

    third = await repository.claim_next()
    assert third is not None
    assert third.user_id == 1
    assert third.id != first.id


@pytest.mark.asyncio
async def test_fair_claim_query_uses_queue_and_user_status_indexes(
    tmp_path, monkeypatch
):
    database_path = tmp_path / "fair-query-plan.db"
    monkeypatch.setattr(
        database_connection,
        "settings",
        SimpleNamespace(database_path=database_path),
    )
    await initialize_database()

    query = """
        SELECT queued.*
        FROM jobs AS queued
        WHERE queued.status = 'queued'
        ORDER BY (
            SELECT COUNT(*)
            FROM jobs AS active
            WHERE active.user_id = queued.user_id
              AND active.status IN ('running', 'delivering')
        ), queued.id
        LIMIT 1
    """

    async with aiosqlite.connect(database_path) as db:
        cursor = await db.execute("EXPLAIN QUERY PLAN " + query)
        plan = " ".join(str(row[3]) for row in await cursor.fetchall())

    assert "idx_jobs_status_id" in plan
    assert "idx_jobs_user_status" in plan

@pytest.mark.asyncio
async def test_independent_repositories_claim_each_job_once(tmp_path, monkeypatch):
    database_path = tmp_path / "independent-repositories.db"
    monkeypatch.setattr(
        database_connection,
        "settings",
        SimpleNamespace(database_path=database_path),
    )
    await initialize_database()

    async with aiosqlite.connect(database_path) as db:
        await db.executemany(
            """
            INSERT INTO jobs (user_id, chat_id, repo_url, status)
            VALUES (?, ?, ?, 'queued')
            """,
            [
                (user_id, user_id, f"https://github.com/example/independent-{user_id}.zip")
                for user_id in range(1, 21)
            ],
        )
        await db.commit()

    repositories = [SQLiteJobRepository(database_path) for _ in range(3)]
    claims = await asyncio.gather(
        *(repositories[index % len(repositories)].claim_next() for index in range(30))
    )

    claimed_ids = [job.id for job in claims if job is not None]
    assert len(claimed_ids) == 20
    assert len(set(claimed_ids)) == 20


@pytest.mark.asyncio
async def test_claim_waits_for_external_sqlite_writer_then_succeeds(
    tmp_path, monkeypatch
):
    database_path = tmp_path / "sqlite-lock-contention.db"
    monkeypatch.setattr(
        database_connection,
        "settings",
        SimpleNamespace(database_path=database_path),
    )
    await initialize_database()

    async with aiosqlite.connect(database_path) as db:
        await db.execute(
            """
            INSERT INTO jobs (user_id, chat_id, repo_url, status)
            VALUES (1, 1, 'https://github.com/example/locked.zip', 'queued')
            """
        )
        await db.commit()

    writer = await aiosqlite.connect(database_path, timeout=1)
    await writer.execute("BEGIN IMMEDIATE")

    begin_attempted = threading.Event()
    original_connect = SQLiteConnectionFactory.connect

    @asynccontextmanager
    async def observed_connect(factory):
        async with original_connect(factory) as db:
            def observe_statement(statement):
                if statement.strip().upper() == "BEGIN IMMEDIATE":
                    begin_attempted.set()

            await db.set_trace_callback(observe_statement)
            yield db

    monkeypatch.setattr(SQLiteConnectionFactory, "connect", observed_connect)
    repository = SQLiteJobRepository(database_path)
    claim_task = asyncio.create_task(repository.claim_next())
    try:
        reached_begin = await asyncio.to_thread(begin_attempted.wait, 2)
        assert reached_begin, "claim did not reach BEGIN IMMEDIATE"
        assert not claim_task.done(), "claim should wait while another writer owns the lock"

        await writer.commit()
        claimed = await asyncio.wait_for(claim_task, timeout=2)
    finally:
        if not claim_task.done():
            claim_task.cancel()
            await asyncio.gather(claim_task, return_exceptions=True)
        await writer.close()

    assert claimed is not None
    assert claimed.id == 1
    assert claimed.status is JobStatus.RUNNING

