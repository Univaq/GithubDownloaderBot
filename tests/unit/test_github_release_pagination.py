import pytest

from services.github import GitHubService, MAX_RELEASE_PAGES


@pytest.mark.asyncio
async def test_release_pagination_stops_at_configured_page_limit(monkeypatch):
    service = object.__new__(GitHubService)
    requested_pages = []

    async def fake_get(path, params=None):
        requested_pages.append(params["page"])
        return [
            {
                "tag_name": f"v{params['page']}",
                "name": f"Release {params['page']}",
                "assets": [],
            }
        ]

    monkeypatch.setattr(service, "_get", fake_get)

    releases = await service.get_releases("owner", "repo", per_page=1)

    assert len(releases) == MAX_RELEASE_PAGES
    assert requested_pages == list(range(1, MAX_RELEASE_PAGES + 1))
