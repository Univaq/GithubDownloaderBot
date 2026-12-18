import pytest

from config import env_bool, env_int


@pytest.mark.parametrize("value", ["1", "true", "TRUE", "yes", "On"])
def test_env_bool_accepts_true_values(monkeypatch, value):
    monkeypatch.setenv("FEATURE_FLAG", value)

    assert env_bool("FEATURE_FLAG") is True


@pytest.mark.parametrize("value", ["0", "false", "FALSE", "no", "Off"])
def test_env_bool_accepts_false_values(monkeypatch, value):
    monkeypatch.setenv("FEATURE_FLAG", value)

    assert env_bool("FEATURE_FLAG", default=True) is False


def test_env_bool_uses_default_when_unset(monkeypatch):
    monkeypatch.delenv("FEATURE_FLAG", raising=False)

    assert env_bool("FEATURE_FLAG", default=True) is True


def test_env_bool_rejects_invalid_value(monkeypatch):
    monkeypatch.setenv("FEATURE_FLAG", "treu")

    with pytest.raises(RuntimeError, match="must be a valid boolean"):
        env_bool("FEATURE_FLAG")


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


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("123456789", frozenset({123456789})),
        ("123456789, 987654321", frozenset({123456789, 987654321})),
        ("123456789,123456789", frozenset({123456789})),
        ("", frozenset()),
    ],
)
def test_load_allowed_user_ids(monkeypatch, value, expected):
    from config import load_allowed_user_ids

    monkeypatch.setenv("ALLOWED_USER_IDS", value)

    assert load_allowed_user_ids() == expected


@pytest.mark.parametrize("value", ["abc", "0", "-123", "123, nope"])
def test_load_allowed_user_ids_rejects_invalid_values(monkeypatch, value):
    from config import load_allowed_user_ids

    monkeypatch.setenv("ALLOWED_USER_IDS", value)

    with pytest.raises(RuntimeError, match="ALLOWED_USER_IDS"):
        load_allowed_user_ids()
