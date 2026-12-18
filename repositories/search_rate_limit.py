"""SQLite-backed, atomic per-user search rate limiting."""

import time

import aiosqlite

from config import settings


SEARCH_LIMIT = 5
SEARCH_WINDOW_SECONDS = 60


async def is_search_allowed(user_id: int) -> bool:
    """Atomically consume one search allowance for a user.

    A shared SQLite file coordinates multiple bot processes on the same host.
    """
    now = time.time()
    cutoff = now - SEARCH_WINDOW_SECONDS

    async with aiosqlite.connect(settings.database_path, timeout=30) as db:
        await db.execute("BEGIN IMMEDIATE")
        await db.execute(
            "DELETE FROM search_rate_limits WHERE created_at <= ?",
            (cutoff,),
        )
        cursor = await db.execute(
            """
            SELECT COUNT(*)
            FROM search_rate_limits
            WHERE user_id = ? AND created_at > ?
            """,
            (user_id, cutoff),
        )
        row = await cursor.fetchone()

        if row[0] >= SEARCH_LIMIT:
            await db.commit()
            return False

        await db.execute(
            """
            INSERT INTO search_rate_limits (user_id, created_at)
            VALUES (?, ?)
            """,
            (user_id, now),
        )
        await db.commit()
        return True
