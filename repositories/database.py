import asyncio
import weakref

import aiosqlite

from repositories.database_connection import connect_database


JOB_RETENTION_DAYS = 30
JOB_RECOVERY_SCHEMA_VERSION = 2
SQLITE_INITIALIZATION_RETRY_SECONDS = 30.0
_DATABASE_INITIALIZATION_LOCKS = weakref.WeakKeyDictionary()


async def _retry_locked_operation(operation):
    """Retry SQLite startup operations that can race while enabling WAL/schema."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + SQLITE_INITIALIZATION_RETRY_SECONDS
    delay = 0.05

    while True:
        try:
            return await operation()
        except aiosqlite.OperationalError as exc:
            if "locked" not in str(exc).lower() or loop.time() >= deadline:
                raise
            await asyncio.sleep(delay)
            delay = min(delay * 2, 0.5)


SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    chat_id INTEGER NOT NULL,
    repo_url TEXT NOT NULL,
    job_type TEXT NOT NULL DEFAULT 'source',
    file_name TEXT,
    status TEXT NOT NULL DEFAULT 'queued',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    error TEXT,
    queue_message_id INTEGER,
    queue_chat_id INTEGER
);

CREATE INDEX IF NOT EXISTS idx_jobs_status_id
ON jobs(status, id);

CREATE INDEX IF NOT EXISTS idx_jobs_user_created
ON jobs(user_id, created_at);

CREATE INDEX IF NOT EXISTS idx_jobs_user_status
ON jobs(user_id, status);

CREATE TABLE IF NOT EXISTS selections (
    id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    chat_id INTEGER NOT NULL,
    download_url TEXT NOT NULL,
    file_name TEXT NOT NULL,
    job_type TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_selections_created
ON selections(created_at);

CREATE TABLE IF NOT EXISTS favorites (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    repo_full_name TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(user_id, repo_full_name)
);

CREATE TABLE IF NOT EXISTS search_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    query TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_search_history_user_created
ON search_history(user_id, created_at);

CREATE INDEX IF NOT EXISTS idx_search_history_user_id
ON search_history(user_id, id DESC);

CREATE TABLE IF NOT EXISTS search_rate_limits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    created_at REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_search_rate_limits_user_created
ON search_rate_limits(user_id, created_at);

CREATE INDEX IF NOT EXISTS idx_search_rate_limits_created
ON search_rate_limits(created_at);

CREATE INDEX IF NOT EXISTS idx_favorites_user_created
ON favorites(user_id, created_at);
"""


async def initialize_database() -> None:
    """Create schema and apply migrations safely during concurrent process startup."""
    # Keep one lock per event loop: pytest and embedded runtimes may create
    # multiple loops, while SQLite retry handling protects other processes.
    loop = asyncio.get_running_loop()
    lock = _DATABASE_INITIALIZATION_LOCKS.get(loop)
    if lock is None:
        lock = asyncio.Lock()
        _DATABASE_INITIALIZATION_LOCKS[loop] = lock
    async with lock:
        await _initialize_database_locked()


async def _initialize_database_locked() -> None:
    async with connect_database() as db:
        # SQLite may return SQLITE_BUSY immediately when multiple processes try
        # to switch a fresh database to WAL at the same time. Retry this startup
        # operation explicitly; busy_timeout alone does not cover every PRAGMA.
        await _retry_locked_operation(
            lambda: db.execute("PRAGMA journal_mode = WAL")
        )
        await _retry_locked_operation(lambda: db.executescript(SCHEMA))

        # Reserve the write lock before inspecting/migrating the schema.
        await _retry_locked_operation(lambda: db.execute("BEGIN IMMEDIATE"))
        try:
            cursor = await db.execute("PRAGMA table_info(jobs)")
            columns = {row[1] for row in await cursor.fetchall()}

            await db.execute("DROP INDEX IF EXISTS idx_jobs_status_created")

            migrations = {
                "job_type": (
                    "ALTER TABLE jobs ADD COLUMN "
                    "job_type TEXT NOT NULL DEFAULT 'source'"
                ),
                "file_name": "ALTER TABLE jobs ADD COLUMN file_name TEXT",
                "updated_at": (
                    "ALTER TABLE jobs ADD COLUMN "
                    "updated_at TEXT NOT NULL DEFAULT ''"
                ),
                "error": "ALTER TABLE jobs ADD COLUMN error TEXT",
                "queue_message_id": (
                    "ALTER TABLE jobs ADD COLUMN queue_message_id INTEGER"
                ),
                "queue_chat_id": (
                    "ALTER TABLE jobs ADD COLUMN queue_chat_id INTEGER"
                ),
            }

            for column, sql in migrations.items():
                if column not in columns:
                    await db.execute(sql)

            await db.execute(
                """
                UPDATE jobs
                SET updated_at = CURRENT_TIMESTAMP
                WHERE updated_at = ''
                """
            )

            await db.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_jobs_terminal_updated
                ON jobs(status, updated_at)
                """
            )

            await db.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_jobs_user_status
                ON jobs(user_id, status)
                """
            )

            await db.execute(
                """
                DELETE FROM selections
                WHERE created_at <= datetime('now', '-24 hours')
                """
            )

            version_cursor = await db.execute("PRAGMA user_version")
            schema_version = int((await version_cursor.fetchone())[0])

            if schema_version < JOB_RECOVERY_SCHEMA_VERSION:
                # Before the delivery marker existed, a legacy RUNNING job
                # might already have reached Telegram. Never replay it.
                await db.execute(
                    """
                    UPDATE jobs
                    SET status = 'failed',
                        updated_at = CURRENT_TIMESTAMP,
                        error = 'Legacy job interrupted during upgrade; delivery outcome unknown'
                    WHERE status = 'running'
                    """
                )
                await db.execute(
                    f"PRAGMA user_version = {JOB_RECOVERY_SCHEMA_VERSION}"
                )
            else:
                # The current worker commits DELIVERING before its first
                # Telegram send. RUNNING therefore means download/preparation
                # only and is safe to retry after a process crash.
                await db.execute(
                    """
                    UPDATE jobs
                    SET status = 'queued',
                        updated_at = CURRENT_TIMESTAMP,
                        error = NULL
                    WHERE status = 'running'
                    """
                )

            # Telegram may have accepted the file even if the response or
            # local completion write was lost. Keep this terminal and never
            # auto-retry it; an operator/user can inspect and retry manually.
            await db.execute(
                """
                UPDATE jobs
                SET status = 'failed',
                    updated_at = CURRENT_TIMESTAMP,
                    error = 'Delivery outcome unknown after restart; automatic retry prevented'
                WHERE status = 'delivering'
                """
            )

            await db.execute(
                """
                DELETE FROM jobs
                WHERE status IN ('completed', 'failed')
                  AND updated_at <= datetime('now', ?)
                """,
                (f"-{JOB_RETENTION_DAYS} days",),
            )

            await db.commit()
        except BaseException:
            await db.rollback()
            raise
