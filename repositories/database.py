from repositories.database_connection import connect_database


JOB_RETENTION_DAYS = 30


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
    """Create the schema and apply migrations under a cross-process write lock.

    Schema creation is idempotent. Legacy column migrations and startup data
    maintenance run in one IMMEDIATE transaction so concurrent bot instances
    cannot both decide to add the same column or process the same stale jobs.
    """
    async with connect_database() as db:
        await db.execute("PRAGMA journal_mode = WAL")
        await db.executescript(SCHEMA)

        # Acquire the SQLite write reservation before inspecting the schema.
        # A second process waits here, then sees the first process's migrations.
        await db.execute("BEGIN IMMEDIATE")
        try:
            cursor = await db.execute("PRAGMA table_info(jobs)")
            columns = {row[1] for row in await cursor.fetchall()}

            # Queue reads filter by status and consume jobs in ascending ID order.
            # Remove the older status/created_at index after the aligned index exists.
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

            # This index depends on the migrated updated_at column.
            await db.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_jobs_terminal_updated
                ON jobs(status, updated_at)
                """
            )

            # Expired selections are no longer usable after 24 hours.
            await db.execute(
                """
                DELETE FROM selections
                WHERE created_at <= datetime('now', '-24 hours')
                """
            )

            await db.execute(
                """
                UPDATE jobs
                SET status = 'failed',
                    updated_at = CURRENT_TIMESTAMP,
                    error = 'Interrupted by process restart'
                WHERE status = 'running'
                """
            )

            # Keep recent terminal outcomes for operational troubleshooting.
            # Never prune queued/running jobs; those are active work.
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
