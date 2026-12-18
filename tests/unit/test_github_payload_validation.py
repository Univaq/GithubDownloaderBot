import pytest

from services.github import GitHubError, GitHubService


@pytest.mark.asyncio
async def test_repository_rejects_invalid_required_fields(monkeypatch):
    service = object.__new__(GitHubService)

    async def fake_get(path, params=None):
        return {"full_name": 123, "html_url": "https://github.com/o/r"}

    monkeypatch.setattr(service, "_get", fake_get)

    with pytest.raises(GitHubError, match="required fields"):
        await service.get_repository("owner", "repo")


@pytest.mark.asyncio
async def test_repository_sanitizes_malformed_optional_fields(monkeypatch):
    service = object.__new__(GitHubService)

    async def fake_get(path, params=None):
        return {
            "full_name": "owner/repo",
            "html_url": "https://github.com/owner/repo",
            "description": 123,
            "stargazers_count": True,
            "forks_count": -1,
            "private": "false",
            "archived": True,
            "size": 42,
            "license": {"spdx_id": 123, "name": "MIT"},
        }

    monkeypatch.setattr(service, "_get", fake_get)

    repository = await service.get_repository("owner", "repo")

    assert repository["description"] is None
    assert repository["stars"] == 0
    assert repository["forks"] == 0
    assert repository["private"] is False
    assert repository["archived"] is True
    assert repository["size"] == 42
    assert repository["license"] == "MIT"


@pytest.mark.asyncio
async def test_search_skips_items_with_malformed_required_fields(monkeypatch):
    service = object.__new__(GitHubService)

    async def fake_get(path, params=None):
        return {
            "items": [
                {"full_name": 123, "html_url": "https://github.com/o/r"},
                {"full_name": "owner/repo", "html_url": "https://github.com/owner/repo",
                 "stargazers_count": "many", "private": "no"},
            ]
        }

    monkeypatch.setattr(service, "_get", fake_get)

    repositories = await service.search_repositories("example")

    assert len(repositories) == 1
    assert repositories[0]["stars"] == 0
    assert repositories[0]["private"] is False


@pytest.mark.asyncio
async def test_releases_skip_malformed_releases_and_assets(monkeypatch):
    service = object.__new__(GitHubService)

    async def fake_get(path, params=None):
        return [
            {"tag_name": 123, "assets": []},
            {
                "tag_name": "v1",
                "name": 42,
                "draft": "false",
                "prerelease": True,
                "assets": [
                    {"name": 123, "browser_download_url": "https://example.com/a"},
                    {"name": "valid.zip", "browser_download_url": "https://example.com/a",
                     "size": True, "content_type": 123},
                ],
            },
        ]

    monkeypatch.setattr(service, "_get", fake_get)

    releases = await service.get_releases("owner", "repo")

    assert len(releases) == 1
    assert releases[0]["name"] == "v1"
    assert releases[0]["draft"] is False
    assert releases[0]["prerelease"] is True
    assert len(releases[0]["assets"]) == 1
    assert releases[0]["assets"][0]["size"] == 0
    assert releases[0]["assets"][0]["content_type"] is None
