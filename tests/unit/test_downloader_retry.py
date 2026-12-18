import asyncio
from pathlib import Path

import httpx
import pytest

from services import downloader


def _status_error(
    status_code: int,
    headers: dict | None = None,
) -> httpx.HTTPStatusError:
    request = httpx.Request("GET", "https://codeload.github.com/example/repo")
    response = httpx.Response(
        status_code,
        headers=headers,
        request=request,
    )
    return httpx.HTTPStatusError(
        f"HTTP {status_code}",
        request=request,
        response=response,
    )


def test_retry_delay_honors_retry_after_seconds() -> None:
    response = httpx.Response(
        429,
        headers={"Retry-After": "12"},
        request=httpx.Request("GET", "https://example.com"),
    )

    assert downloader._retry_delay(1, response) == 12


def test_retry_delay_caps_retry_after() -> None:
    response = httpx.Response(
        503,
        headers={"Retry-After": "120"},
        request=httpx.Request("GET", "https://example.com"),
    )

    assert (
        downloader._retry_delay(1, response)
        == downloader.MAX_RETRY_AFTER_SECONDS
    )


@pytest.mark.asyncio
async def test_download_retries_transient_http_status(monkeypatch) -> None:
    attempts = 0
    delays: list[float] = []
    expected = Path("download.zip")

    async def fake_download(*args, **kwargs):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise _status_error(503, {"Retry-After": "3"})
        return expected

    async def fake_sleep(delay: float) -> None:
        delays.append(delay)

    monkeypatch.setattr(downloader, "download_to_temp_once", fake_download)
    monkeypatch.setattr(asyncio, "sleep", fake_sleep)

    result = await downloader.download_to_temp(
        "https://codeload.github.com/example/repo"
    )

    assert result == expected
    assert attempts == 2
    assert delays == [3]


@pytest.mark.asyncio
async def test_download_does_not_retry_permanent_http_status(monkeypatch) -> None:
    attempts = 0

    async def fake_download(*args, **kwargs):
        nonlocal attempts
        attempts += 1
        raise _status_error(404)

    async def fake_sleep(delay: float) -> None:
        pytest.fail("A permanent HTTP error must not be retried.")

    monkeypatch.setattr(downloader, "download_to_temp_once", fake_download)
    monkeypatch.setattr(asyncio, "sleep", fake_sleep)

    with pytest.raises(httpx.HTTPStatusError):
        await downloader.download_to_temp(
            "https://codeload.github.com/example/repo"
        )

    assert attempts == 1


@pytest.mark.asyncio
async def test_download_stops_after_maximum_attempts(monkeypatch) -> None:
    attempts = 0

    async def fake_download(*args, **kwargs):
        nonlocal attempts
        attempts += 1
        raise _status_error(502)

    async def fake_sleep(delay: float) -> None:
        return None

    monkeypatch.setattr(downloader, "download_to_temp_once", fake_download)
    monkeypatch.setattr(asyncio, "sleep", fake_sleep)

    with pytest.raises(httpx.HTTPStatusError):
        await downloader.download_to_temp(
            "https://codeload.github.com/example/repo"
        )

    assert attempts == downloader.MAX_DOWNLOAD_ATTEMPTS
