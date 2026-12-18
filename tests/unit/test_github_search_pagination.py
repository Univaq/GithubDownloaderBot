import pytest

from services.github import GitHubService, MAX_SEARCH_PAGES


@pytest.mark.asyncio
async def test_repository_search_caps_pages_for_small_page_sizes(monkeypatch):
    service = object.__new__(GitHubService)
    requested_pages = []

    async def fake_get(path, params=None):
        requested_pages.append(params["page"])
        return {
            "items": [
                {
                    "full_name": f"owner/repo-{params['page']}",
                    "html_url": f"https://github.com/owner/repo-{params['page']}",
                }
            ]
        }

    monkeypatch.setattr(service, "_get", fake_get)

    repositories = await service.search_repositories(
        "example",
        per_page=1,
        max_results=1000,
    )

    assert len(repositories) == MAX_SEARCH_PAGES
    assert requested_pages == list(range(1, MAX_SEARCH_PAGES + 1))
