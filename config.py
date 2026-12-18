import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)

    if value is None:
        return default

    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False

    raise RuntimeError(
        f"{name} must be a valid boolean (true/false, yes/no, on/off, or 1/0)."
    )


def env_int(
    name: str,
    default: int,
    minimum: int = 1,
    maximum: int | None = None,
) -> int:
    value = os.getenv(name, str(default)).strip()

    try:
        number = int(value)
    except ValueError as exc:
        raise RuntimeError(
            f"{name} must be a valid integer."
        ) from exc

    if number < minimum:
        raise RuntimeError(
            f"{name} must be at least {minimum}."
        )

    if maximum is not None and number > maximum:
        raise RuntimeError(
            f"{name} must be at most {maximum}."
        )

    return number


def load_allowed_user_ids() -> frozenset[int]:
    raw_value = os.getenv("ALLOWED_USER_IDS", "").strip()
    if not raw_value:
        return frozenset()

    user_ids: set[int] = set()
    for item in raw_value.split(","):
        item = item.strip()
        if not item:
            continue
        if not item.isdigit() or int(item) <= 0:
            raise RuntimeError("ALLOWED_USER_IDS must be a comma-separated list of positive Telegram user IDs.")
        user_ids.add(int(item))
    return frozenset(user_ids)


@dataclass(frozen=True)
class Settings:
    bot_token: str
    github_token: str | None
    use_local_bot_api: bool
    local_bot_api_url: str
    database_path: Path
    downloads_dir: Path
    max_concurrent_jobs: int
    max_queue_size: int
    max_download_bytes: int
    access_mode: str
    allowed_user_ids: frozenset[int]

    @classmethod
    def load(cls) -> "Settings":
        bot_token = os.getenv("BOT_TOKEN", "").strip()

        use_local_bot_api = env_bool(
            "USE_LOCAL_BOT_API",
            False,
        )

        local_bot_api_url = os.getenv(
            "LOCAL_BOT_API_URL",
            "http://127.0.0.1:8081",
        ).strip().rstrip("/")

        if not local_bot_api_url:
            raise RuntimeError(
                "LOCAL_BOT_API_URL cannot be empty."
            )

        parsed_api_url = urlparse(local_bot_api_url)

        if (
            parsed_api_url.scheme not in {"http", "https"}
            or not parsed_api_url.hostname
            or parsed_api_url.username is not None
            or parsed_api_url.password is not None
            or parsed_api_url.query
            or parsed_api_url.fragment
        ):
            raise RuntimeError(
                "LOCAL_BOT_API_URL must be a valid HTTP(S) base URL."
            )

        access_mode = os.getenv("ACCESS_MODE", "public").strip().lower()
        if access_mode not in {"public", "private"}:
            raise RuntimeError("ACCESS_MODE must be either 'public' or 'private'.")

        max_download_mb = env_int(
            "MAX_DOWNLOAD_MB",
            default=49,
        )

        return cls(
            bot_token=bot_token,
            github_token=os.getenv(
                "GITHUB_TOKEN",
                "",
            ).strip() or None,
            use_local_bot_api=use_local_bot_api,
            local_bot_api_url=local_bot_api_url,
            database_path=BASE_DIR / "data" / "jobs.db",
            downloads_dir=BASE_DIR / "downloads",
            max_concurrent_jobs=env_int(
                "MAX_CONCURRENT_JOBS",
                default=1,
                maximum=8,
            ),
            max_queue_size=env_int(
                "MAX_QUEUE_SIZE",
                default=100,
            ),
            max_download_bytes=max_download_mb * 1024 * 1024,
            access_mode=access_mode,
            allowed_user_ids=load_allowed_user_ids(),
        )


settings = Settings.load()

settings.database_path.parent.mkdir(
    parents=True,
    exist_ok=True,
)

settings.downloads_dir.mkdir(
    parents=True,
    exist_ok=True,
)
