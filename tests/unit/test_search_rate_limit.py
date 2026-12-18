import asyncio

import pytest

from config import settings
from repositories.database import initialize_database
from repositories.search_rate_limit import is_search_allowed


@pytest.mark.asyncio
async def test_rate_limit_persists_across_calls_and_blocks_sixth_request(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(settings, "database_path", tmp_path / "rate-limit.db")
    await initialize_database()

    for _ in range(5):
        assert await is_search_allowed(123)

    assert not await is_search_allowed(123)


@pytest.mark.asyncio
async def test_concurrent_requests_cannot_exceed_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_path", tmp_path / "rate-limit.db")
    await initialize_database()

    results = await asyncio.gather(
        *(is_search_allowed(456) for _ in range(12))
    )

    assert sum(results) == 5


@pytest.mark.asyncio
async def test_rate_limits_are_isolated_by_user(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_path", tmp_path / "rate-limit.db")
    await initialize_database()

    for _ in range(5):
        assert await is_search_allowed(1)

    assert not await is_search_allowed(1)
    assert await is_search_allowed(2)
