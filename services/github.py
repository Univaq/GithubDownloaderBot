
import asyncio
import base64
import binascii
import logging
import random
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote, urlparse

import httpx

from config import settings


logger = logging.getLogger(__name__)


def _non_empty_string(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _optional_string(value) -> str | None:
    return value if isinstance(value, str) else None


def _non_negative_int(value, default: int = 0) -> int:
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return default


def _boolean(value, default: bool = False) -> bool:
    return value if isinstance(value, bool) else default


GITHUB_API = "https://api.github.com"
MAX_API_ATTEMPTS = 3
API_RETRYABLE_STATUSES = {408, 500, 502, 503, 504}
API_RETRY_AFTER_CAP_SECONDS = 10.0
API_RETRY_BASE_SECONDS = 0.5
MAX_README_BYTES = 1024 * 1024
MAX_RELEASE_PAGES = 10
MAX_SEARCH_PAGES = 10


class GitHubError(Exception):
    """Base exception for GitHub API errors."""


class GitHubNotFoundError(GitHubError):
    """Repository or resource was not found."""


class GitHubRateLimitError(GitHubError):
    """GitHub API rate limit was reached."""


class GitHubService:
    def __init__(self) -> None:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "GitHubFinderBot/1.0",
        }

        if settings.github_token:
            headers["Authorization"] = (
                f"Bearer {settings.github_token}"
            )

        self.client = httpx.AsyncClient(
            base_url=GITHUB_API,
            headers=headers,
            timeout=httpx.Timeout(
                connect=10.0,
                read=20.0,
                write=10.0,
                pool=10.0,
            ),
            follow_redirects=True,
            max_redirects=5,
        )

    async def close(self) -> None:
        await self.client.aclose()

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.close()

    @staticmethod
    def parse_repository_url(
        url: str,
    ) -> tuple[str, str] | None:
        """Parse a GitHub repository URL into owner and repository."""
        try:
            parsed = urlparse(url.strip())

            if parsed.scheme not in {"https", "http"}:
                return None

            if parsed.hostname not in {"github.com", "www.github.com"}:
                return None

            if (
                parsed.username is not None
                or parsed.password is not None
                or parsed.port is not None
            ):
                return None

        except (AttributeError, TypeError, ValueError):
            return None

        parts = [part for part in parsed.path.split("/") if part]

        if len(parts) != 2:
            return None

        owner, repo = parts

        if repo.endswith(".git"):
            repo = repo[:-4]

        if not owner or not repo:
            return None

        if any(char in owner + repo for char in ("?", "#", "\\", "\x00")):
            return None

        return owner, repo

    @staticmethod
    def _retry_delay(
        attempt: int,
        response: httpx.Response | None = None,
    ) -> float:
        """Calculate a short bounded retry delay for GitHub API requests."""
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
                    return min(delay, API_RETRY_AFTER_CAP_SECONDS)

        backoff = API_RETRY_BASE_SECONDS * (2 ** (attempt - 1))
        return min(
            backoff + random.uniform(0.0, 0.25),
            API_RETRY_AFTER_CAP_SECONDS,
        )

    async def _get(
        self,
        path: str,
        params: dict | None = None,
    ):
        for attempt in range(1, MAX_API_ATTEMPTS + 1):
            try:
                response = await self.client.get(path, params=params)
            except httpx.TransportError as exc:
                if attempt >= MAX_API_ATTEMPTS:
                    if isinstance(exc, httpx.TimeoutException):
                        logger.warning("GitHub API request timed out: %s", path)
                        raise GitHubError(
                            "GitHub API request timed out."
                        ) from exc

                    logger.warning("GitHub API connection failed: %s", path)
                    raise GitHubError(
                        "Could not connect to GitHub API."
                    ) from exc

                delay = self._retry_delay(attempt)
                logger.warning(
                    "GitHub API transport error for %s; retrying attempt "
                    "%s of %s after %.2f seconds.",
                    path,
                    attempt + 1,
                    MAX_API_ATTEMPTS,
                    delay,
                )
                await asyncio.sleep(delay)
                continue

            if (
                response.status_code in API_RETRYABLE_STATUSES
                and attempt < MAX_API_ATTEMPTS
            ):
                delay = self._retry_delay(attempt, response)
                logger.warning(
                    "GitHub API returned HTTP %s for %s; retrying attempt "
                    "%s of %s after %.2f seconds.",
                    response.status_code,
                    path,
                    attempt + 1,
                    MAX_API_ATTEMPTS,
                    delay,
                )
                await asyncio.sleep(delay)
                continue

            if response.status_code == 404:
                raise GitHubNotFoundError(
                    "The requested repository or resource was not found."
                )

            if response.status_code in {403, 429}:
                remaining = response.headers.get("X-RateLimit-Remaining")
                retry_after = response.headers.get("Retry-After")
                try:
                    error_payload = response.json()
                except ValueError:
                    error_payload = {}

                error_message = (
                    error_payload.get("message", "").casefold()
                    if isinstance(error_payload, dict)
                    and isinstance(error_payload.get("message"), str)
                    else ""
                )
                rate_limit_message = (
                    "rate limit" in error_message
                    or "secondary rate" in error_message
                    or "abuse detection" in error_message
                )

                if (
                    remaining == "0"
                    or response.status_code == 429
                    or retry_after is not None
                    or rate_limit_message
                ):
                    raise GitHubRateLimitError(
                        "GitHub API rate limit exceeded."
                    )

            try:
                response.raise_for_status()
            except httpx.HTTPStatusError as exc:
                logger.warning(
                    "GitHub API returned HTTP %s for %s",
                    response.status_code,
                    path,
                )
                raise GitHubError(
                    f"GitHub API returned HTTP {response.status_code}."
                ) from exc

            try:
                return response.json()
            except ValueError as exc:
                raise GitHubError(
                    "GitHub API returned an invalid JSON response."
                ) from exc

        raise GitHubError("GitHub API request failed after all retry attempts.")

    async def search_repositories(
        self,
        query: str,
        per_page: int = 100,
        max_results: int = 20,
    ) -> list[dict]:
        """Fetch repository search results across GitHub API pages."""
        query = query.strip()

        if not query:
            return []

        # GitHub repository search allows up to 100 items per API page.
        per_page = min(max(per_page, 1), 100)
        max_results = min(max(max_results, 1), 1000)
        # Bound worst-case API usage even when a caller requests tiny pages.
        # GitHub search also exposes at most 1,000 results per query.
        max_results = min(max_results, per_page * MAX_SEARCH_PAGES)

        repositories: list[dict] = []
        page = 1

        while len(repositories) < max_results:
            page_size = min(per_page, max_results - len(repositories))

            data = await self._get(
                "/search/repositories",
                params={
                    "q": query,
                    # Use GitHub default best-match ranking, so exact/name
                    # matches are not buried behind higher-star repositories.
                    "per_page": page_size,
                    "page": page,
                },
            )

            if not isinstance(data, dict):
                raise GitHubError("Invalid repository search response.")

            items = data.get("items", [])

            if not isinstance(items, list):
                raise GitHubError("Invalid repository search results.")

            for item in items:
                if not isinstance(item, dict):
                    continue

                full_name = item.get("full_name")
                html_url = item.get("html_url")

                if not _non_empty_string(full_name) or not _non_empty_string(html_url):
                    continue

                repositories.append(
                    {
                        "full_name": full_name,
                        "description": _optional_string(item.get("description")),
                        "html_url": html_url,
                        "default_branch": (
                            item["default_branch"]
                            if _non_empty_string(item.get("default_branch"))
                            else "main"
                        ),
                        "stars": _non_negative_int(item.get("stargazers_count")),
                        "language": _optional_string(item.get("language")),
                        "private": _boolean(item.get("private")),
                    }
                )

                if len(repositories) >= max_results:
                    break

            if len(items) < page_size or not items:
                break

            page += 1

        return repositories


    async def get_repository(
        self,
        owner: str,
        repo: str,
    ) -> dict:
        data = await self._get(
            f"/repos/{quote(owner, safe='')}/"
            f"{quote(repo, safe='')}"
        )

        if not isinstance(data, dict):
            raise GitHubError("Invalid repository response.")

        full_name = data.get("full_name")
        html_url = data.get("html_url")
        if not _non_empty_string(full_name) or not _non_empty_string(html_url):
            raise GitHubError("Repository response is missing valid required fields.")

        license_data = data.get("license")
        license_name = None
        if isinstance(license_data, dict):
            license_name = _optional_string(license_data.get("spdx_id"))
            if not license_name:
                license_name = _optional_string(license_data.get("name"))

        return {
            "full_name": full_name,
            "description": _optional_string(data.get("description")),
            "html_url": html_url,
            "default_branch": (
                data["default_branch"]
                if _non_empty_string(data.get("default_branch"))
                else "main"
            ),
            "stars": _non_negative_int(data.get("stargazers_count")),
            "forks": _non_negative_int(data.get("forks_count")),
            "open_issues": _non_negative_int(data.get("open_issues_count")),
            "watchers": _non_negative_int(data.get("subscribers_count")),
            "language": _optional_string(data.get("language")),
            "license": license_name,
            "created_at": _optional_string(data.get("created_at")),
            "updated_at": _optional_string(data.get("updated_at")),
            "pushed_at": _optional_string(data.get("pushed_at")),
            "private": _boolean(data.get("private")),
            "archived": _boolean(data.get("archived")),
            "fork": _boolean(data.get("fork")),
            "size": _non_negative_int(data.get("size")),
        }

    async def get_repository_from_url(self, url: str) -> dict:
        parsed = self.parse_repository_url(url)

        if parsed is None:
            raise ValueError(
                "Please provide a valid GitHub repository URL, "
                "for example: "
                "https://github.com/owner/repository"
            )

        owner, repo = parsed
        return await self.get_repository(owner, repo)

    async def get_releases(
        self,
        owner: str,
        repo: str,
        per_page: int = 100,
    ) -> list[dict]:
        """Fetch at most ten pages of releases to bound API usage."""
        per_page = min(max(per_page, 1), 100)

        path = (
            f"/repos/{quote(owner, safe='')}/"
            f"{quote(repo, safe='')}/releases"
        )

        releases = []
        page = 1

        while page <= MAX_RELEASE_PAGES:
            data = await self._get(
                path,
                params={
                    "per_page": per_page,
                    "page": page,
                },
            )

            if not isinstance(data, list):
                raise GitHubError("Invalid releases response.")

            for item in data:
                if not isinstance(item, dict):
                    continue

                tag_name = item.get("tag_name")

                if not _non_empty_string(tag_name):
                    continue

                assets = []
                raw_assets = item.get("assets", [])

                if not isinstance(raw_assets, list):
                    raw_assets = []

                for asset in raw_assets:
                    if not isinstance(asset, dict):
                        continue

                    name = asset.get("name")
                    download_url = asset.get("browser_download_url")

                    if not _non_empty_string(name) or not _non_empty_string(download_url):
                        continue

                    assets.append(
                        {
                            "name": name,
                            "size": _non_negative_int(asset.get("size")),
                            "download_url": download_url,
                            "content_type": _optional_string(asset.get("content_type")),
                        }
                    )

                releases.append(
                    {
                        "tag_name": tag_name,
                        "name": (
                            item["name"]
                            if _non_empty_string(item.get("name"))
                            else tag_name
                        ),
                        "draft": _boolean(item.get("draft")),
                        "prerelease": _boolean(item.get("prerelease")),
                        "published_at": _optional_string(item.get("published_at")),
                        "html_url": _optional_string(item.get("html_url")),
                        "assets": assets,
                    }
                )

            if len(data) < per_page:
                break

            page += 1

        return releases

    @staticmethod
    def get_source_url(
        owner: str,
        repo: str,
        ref: str,
    ) -> str:
        """Build a GitHub codeload URL for a branch, tag, or commit."""
        owner_path = quote(owner, safe="")
        repo_path = quote(repo, safe="")
        ref_path = quote(ref, safe="")

        return (
            f"https://codeload.github.com/{owner_path}/"
            f"{repo_path}/zip/{ref_path}"
        )

    async def get_readme_files(
        self,
        owner: str,
        repo: str,
    ) -> list[dict]:
        """Return README files available in the repository root."""
        response = await self._get(
            f"/repos/{quote(owner, safe='')}/"
            f"{quote(repo, safe='')}/contents"
        )

        if not isinstance(response, list):
            return []

        readme_files = []

        supported_extensions = (
            ".md",
            ".markdown",
            ".rst",
            ".txt",
            ".html",
            ".htm",
            ".mdx",
        )

        for item in response:
            if not isinstance(item, dict):
                continue

            if item.get("type") != "file":
                continue

            name = item.get("name")
            if not isinstance(name, str) or not name:
                continue

            lower_name = name.lower()

            if not lower_name.startswith("readme"):
                continue

            if (
                lower_name == "readme"
                or any(
                    lower_name.endswith(extension)
                    for extension in supported_extensions
                )
            ):
                file_path = item.get("path", name)
                download_url = item.get("download_url")
                html_url = item.get("html_url")

                # Ignore malformed entries rather than allowing unexpected
                # API field types to break the entire README listing.
                if not isinstance(file_path, str) or not file_path:
                    continue
                if download_url is not None and not isinstance(download_url, str):
                    continue
                if html_url is not None and not isinstance(html_url, str):
                    continue

                readme_files.append(
                    {
                        "name": name,
                        "path": file_path,
                        "download_url": download_url,
                        "html_url": html_url,
                    }
                )

        return sorted(
            readme_files,
            key=lambda item: (
                item["name"].lower() != "readme.md",
                item["name"].lower(),
            ),
        )

    async def get_readme_content(
        self,
        owner: str,
        repo: str,
        path: str,
    ) -> str:
        """Fetch and decode a README file from GitHub."""
        if (
            not path
            or path.startswith("/")
            or "\x00" in path
        ):
            raise ValueError("Invalid README path.")

        api_path = (
            f"/repos/{quote(owner, safe='')}/"
            f"{quote(repo, safe='')}/contents/"
            f"{quote(path, safe='/')}"
        )

        data = await self._get(api_path)

        if not isinstance(data, dict):
            raise GitHubError("Invalid README response.")

        content = data.get("content")
        encoding = data.get("encoding")

        if encoding == "base64":
            if not isinstance(content, str):
                raise GitHubError("Invalid README content encoding response.")
            try:
                # GitHub may wrap Base64 content in ASCII whitespace.
                # Remove only the permitted whitespace, then keep strict
                # validation so arbitrary invalid characters are rejected.
                max_encoded_size = ((MAX_README_BYTES + 2) // 3) * 4
                if len(content) > max_encoded_size + 4096:
                    raise GitHubError(
                        "README content exceeds the configured size limit."
                    )
                normalized_content = content.translate(
                    str.maketrans("", "", " " + chr(9) + chr(13) + chr(10))
                )
                if len(normalized_content) > max_encoded_size:
                    raise GitHubError(
                        "README content exceeds the configured size limit."
                    )
                decoded = base64.b64decode(
                    normalized_content,
                    validate=True,
                )
                if len(decoded) > MAX_README_BYTES:
                    raise GitHubError(
                        "README content exceeds the configured size limit."
                    )
                return decoded.decode("utf-8-sig")
            except GitHubError:
                raise
            except (binascii.Error, UnicodeDecodeError, ValueError) as exc:
                raise GitHubError(
                    "Failed to decode README content."
                ) from exc

        download_url = data.get("download_url")

        if download_url is not None and not isinstance(download_url, str):
            raise GitHubError("Invalid README download URL.")

        if not download_url:
            raise GitHubError(
                "README content is unavailable through "
                "the GitHub Contents API."
            )

        try:
            parsed_url = urlparse(download_url)

            if (
                parsed_url.scheme != "https"
                or parsed_url.hostname
                not in {
                    "raw.githubusercontent.com",
                    "github.com",
                }
                or parsed_url.username is not None
                or parsed_url.password is not None
                or parsed_url.port not in (None, 443)
            ):
                raise GitHubError(
                    "The README download URL is not allowed."
                )

            # Do not forward the GitHub API authorization header to
            # a different host.
            chunks: list[bytes] = []
            downloaded = 0

            async with httpx.AsyncClient(
                timeout=httpx.Timeout(
                    connect=10.0,
                    read=20.0,
                    write=10.0,
                    pool=10.0,
                ),
                follow_redirects=False,
            ) as download_client:
                async with download_client.stream(
                    "GET",
                    download_url,
                ) as response:
                    response.raise_for_status()
                    content_length = response.headers.get("content-length")
                    if content_length is not None:
                        if not content_length.isdigit():
                            raise GitHubError(
                                "The README server returned an invalid file size."
                            )
                        if int(content_length) > MAX_README_BYTES:
                            raise GitHubError(
                                "README content exceeds the configured size limit."
                            )

                    async for chunk in response.aiter_bytes(64 * 1024):
                        downloaded += len(chunk)
                        if downloaded > MAX_README_BYTES:
                            raise GitHubError(
                                "README content exceeds the configured size limit."
                            )
                        chunks.append(chunk)

            return b"".join(chunks).decode("utf-8-sig")

        except GitHubError:
            raise

        except (
            httpx.RequestError,
            httpx.HTTPStatusError,
            UnicodeDecodeError,
            ValueError,
        ) as exc:
            logger.warning(
                "Failed to download README file: %s",
                path,
            )
            raise GitHubError(
                "Failed to download README content."
            ) from exc
