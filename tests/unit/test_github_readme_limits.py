import base64

import httpx
import pytest

from services.github import GitHubError, GitHubService, MAX_README_BYTES


class FakeStreamResponse:
    def __init__(self, chunks, headers=None):
        self.chunks = chunks
        self.headers = headers or {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    def raise_for_status(self):
        return None

    async def aiter_bytes(self, chunk_size):
        for chunk in self.chunks:
            yield chunk


class FakeDownloadClient:
    def __init__(self, response):
        self.response = response

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    def stream(self, method, url):
        assert method == "GET"
        assert url == "https://raw.githubusercontent.com/o/r/main/README.md"
        return self.response


@pytest.mark.asyncio
async def test_readme_raw_download_streams_within_size_limit(monkeypatch):
    service = object.__new__(GitHubService)

    async def fake_get(path):
        return {
            "content": None,
            "encoding": "none",
            "download_url": "https://raw.githubusercontent.com/o/r/main/README.md",
        }

    monkeypatch.setattr(service, "_get", fake_get)
    response = FakeStreamResponse([b"hello ", b"world"])
    monkeypatch.setattr(
        "services.github.httpx.AsyncClient",
        lambda **kwargs: FakeDownloadClient(response),
    )

    assert await service.get_readme_content("o", "r", "README.md") == "hello world"


@pytest.mark.asyncio
async def test_readme_raw_download_rejects_oversized_content(monkeypatch):
    service = object.__new__(GitHubService)

    async def fake_get(path):
        return {
            "content": None,
            "encoding": "none",
            "download_url": "https://raw.githubusercontent.com/o/r/main/README.md",
        }

    monkeypatch.setattr(service, "_get", fake_get)
    response = FakeStreamResponse(
        [b"x" * (MAX_README_BYTES + 1)]
    )
    monkeypatch.setattr(
        "services.github.httpx.AsyncClient",
        lambda **kwargs: FakeDownloadClient(response),
    )

    with pytest.raises(GitHubError, match="size limit"):
        await service.get_readme_content("o", "r", "README.md")


@pytest.mark.asyncio
async def test_readme_raw_download_rejects_oversized_content_length(monkeypatch):
    service = object.__new__(GitHubService)

    async def fake_get(path):
        return {
            "content": None,
            "encoding": "none",
            "download_url": "https://raw.githubusercontent.com/o/r/main/README.md",
        }

    monkeypatch.setattr(service, "_get", fake_get)
    response = FakeStreamResponse(
        [],
        headers={"content-length": str(MAX_README_BYTES + 1)},
    )
    monkeypatch.setattr(
        "services.github.httpx.AsyncClient",
        lambda **kwargs: FakeDownloadClient(response),
    )

    with pytest.raises(GitHubError, match="size limit"):
        await service.get_readme_content("o", "r", "README.md")


@pytest.mark.asyncio
async def test_readme_base64_rejects_oversized_content_before_decode(monkeypatch):
    service = object.__new__(GitHubService)

    async def fake_get(path):
        return {
            "content": base64.b64encode(b"x" * (MAX_README_BYTES + 1)).decode(),
            "encoding": "base64",
        }

    monkeypatch.setattr(service, "_get", fake_get)

    with pytest.raises(GitHubError, match="size limit"):
        await service.get_readme_content("o", "r", "README.md")
