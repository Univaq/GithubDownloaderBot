import pytest

from middlewares.access_control import AccessControlMiddleware

@pytest.mark.asyncio
async def test_rate_limiter_allows_short_burst_then_blocks(monkeypatch):
    import middlewares.access_control as access_control

    monkeypatch.setattr(access_control.time, "monotonic", lambda: 100.0)
    middleware = AccessControlMiddleware()

    results = [
        await middleware._consume(123456789)
        for _ in range(int(middleware._BURST_CAPACITY) + 1)
    ]

    assert all(allowed for allowed, _ in results[:-1])
    assert results[-1][0] is False
    assert results[-1][1] is True


@pytest.mark.asyncio
async def test_rate_limiter_sends_warning_only_once_during_cooldown(monkeypatch):
    import middlewares.access_control as access_control

    monkeypatch.setattr(access_control.time, "monotonic", lambda: 100.0)
    middleware = AccessControlMiddleware()

    for _ in range(int(middleware._BURST_CAPACITY)):
        await middleware._consume(987654321)

    first = await middleware._consume(987654321)
    second = await middleware._consume(987654321)

    assert first == (False, True)
    assert second == (False, False)



@pytest.mark.asyncio
async def test_private_mode_silently_ignores_unauthorized_user(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    import middlewares.access_control as access_control

    monkeypatch.setattr(
        access_control,
        "settings",
        SimpleNamespace(access_mode="private", allowed_user_ids=frozenset({111})),
    )

    middleware = AccessControlMiddleware()
    middleware._consume = AsyncMock()  # type: ignore[method-assign]
    handler = AsyncMock()
    event = SimpleNamespace(from_user=SimpleNamespace(id=222))

    result = await middleware(handler, event, {})

    assert result is None
    handler.assert_not_awaited()
    middleware._consume.assert_not_awaited()
    assert middleware._states == {}
