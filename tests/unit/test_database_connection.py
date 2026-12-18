import aiosqlite
import pytest

from config import settings
from repositories.database import initialize_database
from repositories.database_connection import connect_database


@pytest.mark.asyncio
async def test_database_uses_wal_and_consistent_connection_pragmas(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(settings, "database_path", tmp_path / "pragmas.db")
    await initialize_database()

    async with connect_database() as db:
        cursor = await db.execute("PRAGMA journal_mode")
        journal_mode = (await cursor.fetchone())[0].lower()

        cursor = await db.execute("PRAGMA busy_timeout")
        busy_timeout = (await cursor.fetchone())[0]

        cursor = await db.execute("PRAGMA synchronous")
        synchronous = (await cursor.fetchone())[0]

    assert journal_mode == "wal"
    assert busy_timeout == 30_000
    assert synchronous == 1  # NORMAL


@pytest.mark.asyncio
async def test_database_integrity_after_concurrent_initialization(
    tmp_path, monkeypatch
):
    database_path = tmp_path / "integrity.db"
    monkeypatch.setattr(settings, "database_path", database_path)

    import asyncio

    await asyncio.gather(
        *(initialize_database() for _ in range(5))
    )

    async with aiosqlite.connect(database_path) as db:
        cursor = await db.execute("PRAGMA integrity_check")
        result = (await cursor.fetchone())[0]

    assert result == "ok"
