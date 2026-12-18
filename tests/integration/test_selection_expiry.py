from types import SimpleNamespace

import aiosqlite
import pytest

import repositories.database_connection as database_connection
from repositories.database import initialize_database
from repositories.selections import create_selection, get_selection


@pytest.mark.asyncio
async def test_expired_selection_is_rejected_and_pruned_on_startup(
    tmp_path, monkeypatch
):
    db_path = tmp_path / "selections.db"
    monkeypatch.setattr(
        database_connection,
        "settings",
        SimpleNamespace(database_path=db_path),
    )

    await initialize_database()

    expired_id = await create_selection(
        user_id=10,
        chat_id=20,
        download_url="https://example.com/expired.zip",
        file_name="expired.zip",
        job_type="asset",
    )
    active_id = await create_selection(
        user_id=11,
        chat_id=21,
        download_url="https://example.com/active.zip",
        file_name="active.zip",
        job_type="source",
    )

    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            """
            UPDATE selections
            SET created_at = datetime('now', '-25 hours')
            WHERE id = ?
            """,
            (expired_id,),
        )
        await db.commit()

    assert await get_selection(expired_id) is None
    assert (await get_selection(active_id))["file_name"] == "active.zip"

    await initialize_database()

    async with aiosqlite.connect(db_path) as db:
        cursor = await db.execute("SELECT id FROM selections ORDER BY id")
        remaining_ids = {row[0] for row in await cursor.fetchall()}
    assert remaining_ids == {active_id}
