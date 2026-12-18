import pytest

from config import env_int


def test_env_int_accepts_value_at_maximum(monkeypatch):
    monkeypatch.setenv("MAX_CONCURRENT_JOBS", "8")

    assert env_int("MAX_CONCURRENT_JOBS", default=1, maximum=8) == 8


def test_env_int_rejects_value_above_maximum(monkeypatch):
    monkeypatch.setenv("MAX_CONCURRENT_JOBS", "9")

    with pytest.raises(RuntimeError, match="must be at most 8"):
        env_int("MAX_CONCURRENT_JOBS", default=1, maximum=8)


def test_env_int_rejects_value_below_minimum(monkeypatch):
    monkeypatch.setenv("MAX_CONCURRENT_JOBS", "0")

    with pytest.raises(RuntimeError, match="must be at least 1"):
        env_int("MAX_CONCURRENT_JOBS", default=1, maximum=8)
