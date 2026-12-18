import asyncio

import aiosqlite
import pytest

from types import SimpleNamespace

import repositories.database_connection as database_connection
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
