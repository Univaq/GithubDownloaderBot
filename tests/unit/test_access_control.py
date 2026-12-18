import pytest

from middlewares.access_control import AccessControlMiddleware


@pytest.mark.asyncio
async def test_rate_limiter_allows_short_burst_then_blocks():
    middleware = AccessControlMiddleware()

    results = [
        await middleware._consume(123456789)
        for _ in range(middleware._BURST_CAPACITY.__int__() + 1)
    ]

    assert all(allowed for allowed, _ in results[:-1])
    assert results[-1][0] is False
    assert results[-1][1] is True


@pytest.mark.asyncio
async def test_rate_limiter_sends_warning_only_once_during_cooldown():
    middleware = AccessControlMiddleware()

    for _ in range(int(middleware._BURST_CAPACITY)):
        await middleware._consume(987654321)

    first = await middleware._consume(987654321)
    second = await middleware._consume(987654321)

    assert first == (False, True)
    assert second == (False, False)
