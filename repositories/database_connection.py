"""Shared SQLite connection policy for repository modules."""

from contextlib import asynccontextmanager
from typing import AsyncIterator

import aiosqlite

from config import settings


SQLITE_BUSY_TIMEOUT_MS = 30_000


@asynccontextmanager
async def connect_database() -> AsyncIterator[aiosqlite.Connection]:
    """Open a configured connection with consistent lock-wait behavior."""
    async with aiosqlite.connect(
        settings.database_path,
        timeout=SQLITE_BUSY_TIMEOUT_MS / 1000,
    ) as db:
        await db.execute(f"PRAGMA busy_timeout = {SQLITE_BUSY_TIMEOUT_MS}")
        await db.execute("PRAGMA synchronous = NORMAL")
        yield db
