import pytest

from handlers import search


@pytest.fixture(autouse=True)
def reset_search_rate_limit_state():
    search._user_searches.clear()
    search._last_search_cleanup = 0.0
    yield
    search._user_searches.clear()
    search._last_search_cleanup = 0.0


def test_search_rate_limit_still_blocks_sixth_request(monkeypatch):
    monkeypatch.setattr(search.time, "monotonic", lambda: 100.0)

    for _ in range(search.SEARCH_LIMIT):
        assert search.is_search_allowed(123)

    assert not search.is_search_allowed(123)


def test_periodic_cleanup_removes_inactive_users(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(search.time, "monotonic", lambda: now[0])

    assert search.is_search_allowed(123)
    assert 123 in search._user_searches

    now[0] += search.SEARCH_WINDOW_SECONDS + 1
    assert search.is_search_allowed(456)

    assert 123 not in search._user_searches
    assert list(search._user_searches) == [456]


def test_cleanup_preserves_users_with_recent_searches(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(search.time, "monotonic", lambda: now[0])

    assert search.is_search_allowed(123)
    now[0] += 30
    assert search.is_search_allowed(456)

    now[0] += 31
    assert search.is_search_allowed(789)

    assert 123 not in search._user_searches
    assert 456 in search._user_searches
    assert 789 in search._user_searches
