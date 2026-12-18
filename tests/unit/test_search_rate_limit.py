import asyncio
from types import SimpleNamespace

import pytest

import repositories.database_connection as database_connection
from repositories.database import initialize_database
from repositories.search_rate_limit import is_search_allowed


@pytest.fixture
def isolated_rate_limit_database(tmp_path, monkeypatch):
    path = tmp_path / "rate-limit.db"
    monkeypatch.setattr(
        database_connection,
        "settings",
        SimpleNamespace(database_path=path),
    )
    return path


@pytest.mark.asyncio
async def test_rate_limit_persists_across_calls_and_blocks_sixth_request(
    isolated_rate_limit_database,
):
    await initialize_database()
    for _ in range(5):
        assert await is_search_allowed(123)
    assert not await is_search_allowed(123)


@pytest.mark.asyncio
async def test_concurrent_requests_cannot_exceed_limit(
    isolated_rate_limit_database,
):
    await initialize_database()
    results = await asyncio.gather(*(is_search_allowed(456) for _ in range(12)))
    assert sum(results) == 5


@pytest.mark.asyncio
async def test_rate_limits_are_isolated_by_user(isolated_rate_limit_database):
    await initialize_database()
    for _ in range(5):
        assert await is_search_allowed(1)
    assert not await is_search_allowed(1)
    assert await is_search_allowed(2)
