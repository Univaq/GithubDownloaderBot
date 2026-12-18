import aiosqlite
import pytest

from github_bot.infrastructure.database.sqlite_job_repository import SQLiteJobRepository


@pytest.mark.asyncio
async def test_enqueue_selection_atomically_creates_job_and_consumes_selection(tmp_path):
    database = tmp_path / "jobs.db"
    async with aiosqlite.connect(database) as db:
        await db.executescript(
            """
            CREATE TABLE selections (
                id TEXT PRIMARY KEY, user_id INTEGER NOT NULL,
                chat_id INTEGER NOT NULL, download_url TEXT NOT NULL,
                file_name TEXT NOT NULL, job_type TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL, chat_id INTEGER NOT NULL,
                repo_url TEXT NOT NULL, job_type TEXT NOT NULL,
                file_name TEXT NOT NULL, queue_message_id INTEGER,
                queue_chat_id INTEGER, status TEXT NOT NULL DEFAULT 'queued',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP, error TEXT
            );
            INSERT INTO selections
                (id, user_id, chat_id, download_url, file_name, job_type)
            VALUES ('valid', 7, 70, 'https://github.com/a/b.zip', 'b.zip', 'source');
            """
        )
        await db.commit()

    repository = SQLiteJobRepository(database)
    job_id = await repository.enqueue_selection(
        "valid", 7, 101, 70, max_queue_size=10, max_active_per_user=5
    )

    assert job_id == 1
    async with aiosqlite.connect(database) as db:
        job = await (await db.execute(
            "SELECT user_id, chat_id, repo_url, queue_message_id, queue_chat_id "
            "FROM jobs WHERE id = ?", (job_id,)
        )).fetchone()
        remaining = await (await db.execute(
            "SELECT COUNT(*) FROM selections WHERE id = 'valid'"
        )).fetchone()
    assert job == (7, 70, "https://github.com/a/b.zip", 101, 70)
    assert remaining[0] == 0


@pytest.mark.asyncio
async def test_enqueue_selection_rejects_other_users_selection(tmp_path):
    database = tmp_path / "jobs.db"
    async with aiosqlite.connect(database) as db:
        await db.executescript(
            """
            CREATE TABLE selections (
                id TEXT PRIMARY KEY, user_id INTEGER NOT NULL,
                chat_id INTEGER NOT NULL, download_url TEXT NOT NULL,
                file_name TEXT NOT NULL, job_type TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL, chat_id INTEGER NOT NULL,
                repo_url TEXT NOT NULL, job_type TEXT NOT NULL,
                file_name TEXT NOT NULL, queue_message_id INTEGER,
                queue_chat_id INTEGER, status TEXT NOT NULL DEFAULT 'queued',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP, error TEXT
            );
            INSERT INTO selections
                (id, user_id, chat_id, download_url, file_name, job_type)
            VALUES ('owned', 7, 70, 'https://github.com/a/b.zip', 'b.zip', 'source');
            """
        )
        await db.commit()

    repository = SQLiteJobRepository(database)
    assert await repository.enqueue_selection(
        "owned", 8, None, None, max_queue_size=10, max_active_per_user=5
    ) is None
