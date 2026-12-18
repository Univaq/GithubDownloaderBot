
import asyncio
import logging
import os
import random
import shutil
import tempfile
import threading
import weakref
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urljoin, urlparse

import aiofiles
import httpx

from config import settings


ALLOWED_HOSTS = {
    "github.com",
    "codeload.github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
}

REDIRECT_STATUSES = {301, 302, 303, 307, 308}
MAX_REDIRECTS = 5
CHUNK_SIZE = 64 * 1024

MAX_DOWNLOAD_ATTEMPTS = 3
RETRY_DELAY_SECONDS = 2.0
MAX_RETRY_AFTER_SECONDS = 30.0
RETRYABLE_HTTP_STATUSES = {408, 429, 500, 502, 503, 504}
DISK_SAFETY_MARGIN_BYTES = 64 * 1024 * 1024

_disk_budget_conditions: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()
_reserved_download_bytes = 0
_disk_budget_lock = threading.Lock()


def _try_reserve_download_bytes(reservation: int, required: int, free: int) -> bool:
    """Atomically reserve process-wide disk capacity across event loops."""
    global _reserved_download_bytes
    with _disk_budget_lock:
        if free - _reserved_download_bytes < required:
            return False
        _reserved_download_bytes += reservation
        return True


def _release_reserved_download_bytes(reservation: int) -> bool:
    """Atomically release a reservation; return False on accounting underflow."""
    global _reserved_download_bytes
    with _disk_budget_lock:
        if _reserved_download_bytes < reservation:
            _reserved_download_bytes = 0
            return False
        _reserved_download_bytes -= reservation
        return True


def _disk_budget_condition_for_current_loop() -> asyncio.Condition:
    loop = asyncio.get_running_loop()
    condition = _disk_budget_conditions.get(loop)
    if condition is None:
        condition = asyncio.Condition()
        _disk_budget_conditions[loop] = condition
    return condition


ProgressCallback = Callable[
    [int, int | None],
    Awaitable[None],
]

logger = logging.getLogger(__name__)


async def acquire_download_storage() -> None:
    """Reserve disk capacity for one download through its upload lifecycle."""
    global _reserved_download_bytes

    reservation = settings.max_download_bytes
    if not isinstance(reservation, int) or reservation <= 0:
        raise ValueError("The configured download size limit is invalid.")

    settings.downloads_dir.mkdir(parents=True, exist_ok=True)

    required = reservation + DISK_SAFETY_MARGIN_BYTES

    condition = _disk_budget_condition_for_current_loop()
    async with condition:
        while True:
            usage = await asyncio.to_thread(
                shutil.disk_usage,
                settings.downloads_dir,
            )

            if usage.free < required:
                if _reserved_download_bytes:
                    # Active downloads may temporarily consume their reserved
                    # capacity; wait for their files to be removed first.
                    # A reservation may be released by another event
                    # loop, whose Condition cannot notify this waiter.
                    try:
                        await asyncio.wait_for(condition.wait(), timeout=1.0)
                    except asyncio.TimeoutError:
                        pass
                    continue

                raise OSError(
                    "Insufficient disk space to start a download. "
                    f"At least {required // (1024 * 1024)} MB of free "
                    "space is required."
                )

            if _try_reserve_download_bytes(
                reservation,
                required,
                usage.free,
            ):
                return

            # A different event loop may own the reservation and cannot notify
            # this loop's Condition. A bounded wait keeps cross-loop waiters
            # responsive while same-loop releases still notify immediately.
            try:
                await asyncio.wait_for(condition.wait(), timeout=1.0)
            except asyncio.TimeoutError:
                pass


async def release_download_storage() -> None:
    """Release one previously acquired download disk reservation."""
    global _reserved_download_bytes

    condition = _disk_budget_condition_for_current_loop()
    async with condition:
        if not _release_reserved_download_bytes(settings.max_download_bytes):
            logger.error("Download disk reservation accounting underflow")
            return
        condition.notify_all()


def is_allowed_github_url(url: str) -> bool:
    """Validate a GitHub download URL."""
    try:
        parsed = urlparse(url)

        return (
            parsed.scheme == "https"
            and parsed.hostname is not None
            and parsed.hostname.lower() in ALLOWED_HOSTS
            and parsed.port in (None, 443)
            and parsed.username is None
            and parsed.password is None
        )
    except (TypeError, ValueError):
        return False


async def download_to_temp_once(
    url: str,
    progress_callback: ProgressCallback | None = None,
) -> Path:
    """Download a file to a temporary path with progress reporting."""
    if not is_allowed_github_url(url):
        raise ValueError("The download URL is not allowed.")

    max_size = settings.max_download_bytes

    if not isinstance(max_size, int) or max_size <= 0:
        raise ValueError("The configured download size limit is invalid.")

    settings.downloads_dir.mkdir(parents=True, exist_ok=True)

    fd, filename = tempfile.mkstemp(
        prefix="ghbot_",
        suffix=".tmp",
        dir=settings.downloads_dir,
    )
    path = Path(filename)

    try:
        os.close(fd)
        fd = -1

        timeout = httpx.Timeout(
            60.0,
            connect=15.0,
        )

        async with httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=False,
            trust_env=False,
            headers={"User-Agent": "GitHubFinderBot/1.0"},
        ) as client:
            current_url = url

            for redirect_count in range(MAX_REDIRECTS + 1):
                if not is_allowed_github_url(current_url):
                    raise ValueError(
                        "The download redirect destination is not allowed."
                    )

                async with client.stream(
                    "GET",
                    current_url,
                ) as response:
                    if response.status_code in REDIRECT_STATUSES:
                        location = response.headers.get("Location")

                        if not location:
                            raise ValueError(
                                "The download redirect has no destination."
                            )

                        if redirect_count >= MAX_REDIRECTS:
                            raise ValueError(
                                "Too many download redirects."
                            )

                        next_url = urljoin(
                            str(response.url),
                            location,
                        )

                        if not is_allowed_github_url(next_url):
                            raise ValueError(
                                "The download redirect destination is not allowed."
                            )

                        current_url = next_url
                        continue

                    response.raise_for_status()

                    if response.status_code != 200:
                        raise ValueError(
                            "The download server returned an unexpected status."
                        )

                    content_type = response.headers.get(
                        "content-type",
                        "",
                    )

                    if content_type.lower().startswith("text/html"):
                        raise ValueError(
                            "The download server returned an HTML page."
                        )

                    content_length = response.headers.get("content-length")

                    if content_length is not None:
                        if not content_length.isdigit():
                            raise ValueError(
                                "The download server returned an invalid file size."
                            )

                        total_size = int(content_length)

                        if total_size > max_size:
                            raise ValueError(
                                "The file exceeds the configured download limit."
                            )
                    else:
                        total_size = None

                    downloaded = 0

                    async with aiofiles.open(path, "wb") as output:
                        async for chunk in response.aiter_bytes(CHUNK_SIZE):
                            if not chunk:
                                continue

                            downloaded += len(chunk)

                            if downloaded > max_size:
                                raise ValueError(
                                    "The file exceeds the configured download limit."
                                )

                            await output.write(chunk)

                            if progress_callback is not None:
                                try:
                                    await progress_callback(
                                        downloaded,
                                        total_size,
                                    )
                                except Exception:
                                    logger.debug(
                                        "Download progress callback failed",
                                        exc_info=True,
                                    )

                    return path

        raise ValueError("The download could not be completed.")

    except BaseException:
        if fd != -1:
            try:
                os.close(fd)
            except OSError:
                pass

        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass

        raise


def _retry_delay(
    attempt: int,
    response: httpx.Response | None = None,
) -> float:
    """Return a bounded delay, honoring a valid Retry-After header."""
    if response is not None:
        retry_after = response.headers.get("Retry-After")
        if retry_after:
            try:
                delay = float(retry_after)
            except ValueError:
                try:
                    retry_at = parsedate_to_datetime(retry_after)
                    if retry_at.tzinfo is None:
                        retry_at = retry_at.replace(tzinfo=timezone.utc)
                    delay = (
                        retry_at - datetime.now(timezone.utc)
                    ).total_seconds()
                except (TypeError, ValueError, OverflowError):
                    delay = -1.0

            if delay >= 0:
                return min(delay, MAX_RETRY_AFTER_SECONDS)

    backoff = RETRY_DELAY_SECONDS * (2 ** (attempt - 1))
    return min(backoff + random.uniform(0.0, 0.5), MAX_RETRY_AFTER_SECONDS)


async def download_to_temp(
    url: str,
    progress_callback: ProgressCallback | None = None,
) -> Path:
    """Download with bounded retries for transient transport and HTTP errors.

    Only the idempotent GET download is retried. Telegram uploads are handled
    separately and must not be blindly repeated after an ambiguous response.
    """
    for attempt in range(1, MAX_DOWNLOAD_ATTEMPTS + 1):
        try:
            return await download_to_temp_once(
                url,
                progress_callback=progress_callback,
            )
        except httpx.HTTPStatusError as exc:
            if (
                exc.response.status_code not in RETRYABLE_HTTP_STATUSES
                or attempt >= MAX_DOWNLOAD_ATTEMPTS
            ):
                raise
            delay = _retry_delay(attempt, exc.response)
            logger.warning(
                "GitHub download returned HTTP %s; retrying attempt %s of %s "
                "after %.1f seconds.",
                exc.response.status_code,
                attempt + 1,
                MAX_DOWNLOAD_ATTEMPTS,
                delay,
            )
        except httpx.TransportError:
            if attempt >= MAX_DOWNLOAD_ATTEMPTS:
                raise
            delay = _retry_delay(attempt)
            logger.warning(
                "Temporary download transport error; retrying attempt %s "
                "of %s after %.1f seconds.",
                attempt + 1,
                MAX_DOWNLOAD_ATTEMPTS,
                delay,
            )

        await asyncio.sleep(delay)

    raise RuntimeError("Download failed after all retry attempts.")


async def delete_temp_file(path: Path) -> None:
    """Delete a temporary file belonging to this bot."""
    root = settings.downloads_dir.resolve()
    target = Path(os.path.abspath(path))

    if target.parent != root:
        raise ValueError("The temporary file path is invalid.")

    if (
        not target.name.startswith("ghbot_")
        or target.suffix != ".tmp"
    ):
        raise ValueError("The temporary file path is invalid.")

    if target.is_symlink():
        raise ValueError(
            "Symbolic links cannot be deleted as temporary files."
        )

    await asyncio.to_thread(
        target.unlink,
        missing_ok=True,
    )
