import asyncio

import httpx
import pytest

from services.github import (
    GitHubNotFoundError,
    GitHubRateLimitError,
    GitHubService,
)


class FakeClient:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0

    async def get(self, path, params=None):
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


def _response(status: int, *, headers: dict | None = None, payload=None):
    return httpx.Response(
        status,
        headers=headers,
        json=payload if payload is not None else {"ok": True},
        request=httpx.Request("GET", "https://api.github.com/test"),
    )


@pytest.mark.asyncio
async def test_api_get_retries_transient_status_and_honors_retry_after(monkeypatch):
    service = object.__new__(GitHubService)
    service.client = FakeClient([
        _response(503, headers={"Retry-After": "4"}),
        _response(200, payload={"result": "ok"}),
    ])
    delays = []

    async def fake_sleep(delay):
        delays.append(delay)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)

    result = await service._get("/test")

    assert result == {"result": "ok"}
    assert service.client.calls == 2
    assert delays == [4]


@pytest.mark.asyncio
async def test_api_get_retries_transport_errors(monkeypatch):
    service = object.__new__(GitHubService)
    service.client = FakeClient([
        httpx.ConnectError("connection reset"),
        _response(200, payload={"result": "ok"}),
    ])
    delays = []

    async def fake_sleep(delay):
        delays.append(delay)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)

    result = await service._get("/test")

    assert result == {"result": "ok"}
    assert service.client.calls == 2
    assert len(delays) == 1


@pytest.mark.asyncio
async def test_api_get_does_not_retry_rate_limit(monkeypatch):
    service = object.__new__(GitHubService)
    service.client = FakeClient([
        _response(429, headers={"Retry-After": "5"}),
    ])

    async def unexpected_sleep(delay):
        pytest.fail("Rate-limit responses must be surfaced, not retried.")

    monkeypatch.setattr(asyncio, "sleep", unexpected_sleep)

    with pytest.raises(GitHubRateLimitError):
        await service._get("/test")

    assert service.client.calls == 1


@pytest.mark.asyncio
async def test_api_get_does_not_retry_not_found(monkeypatch):
    service = object.__new__(GitHubService)
    service.client = FakeClient([_response(404)])

    async def unexpected_sleep(delay):
        pytest.fail("404 responses must not be retried.")

    monkeypatch.setattr(asyncio, "sleep", unexpected_sleep)

    with pytest.raises(GitHubNotFoundError):
        await service._get("/test")

    assert service.client.calls == 1


@pytest.mark.asyncio
async def test_api_get_caps_retry_after(monkeypatch):
    service = object.__new__(GitHubService)
    service.client = FakeClient([
        _response(503, headers={"Retry-After": "120"}),
        _response(200),
    ])
    delays = []

    async def fake_sleep(delay):
        delays.append(delay)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)

    await service._get("/test")

    assert delays == [10.0]



@pytest.mark.asyncio
async def test_api_get_classifies_secondary_rate_limit_without_headers():
    service = object.__new__(GitHubService)
    service.client = FakeClient([
        _response(
            403,
            payload={"message": "You have exceeded a secondary rate limit."},
        ),
    ])

    with pytest.raises(GitHubRateLimitError):
        await service._get("/test")

    assert service.client.calls == 1


@pytest.mark.asyncio
async def test_api_get_does_not_misclassify_permission_denied_as_rate_limit():
    from services.github import GitHubError

    service = object.__new__(GitHubService)
    service.client = FakeClient([
        _response(403, payload={"message": "Resource not accessible by integration"}),
    ])

    with pytest.raises(GitHubError, match="HTTP 403"):
        await service._get("/test")

    assert service.client.calls == 1
