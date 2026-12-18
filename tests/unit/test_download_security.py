import pytest

from services.downloader import is_allowed_github_url
from workers.download_worker import safe_download_filename


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/owner/repo/archive/main.zip",
        "https://codeload.github.com/owner/repo/legacy.zip/main",
        "https://objects.githubusercontent.com/file?signature=abc",
        "https://release-assets.githubusercontent.com/file?token=abc",
    ],
)
def test_github_download_hosts_are_allowed(url):
    assert is_allowed_github_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/owner/repo/archive/main.zip",
        "https://github.com.evil.example/file",
        "https://127.0.0.1/file",
        "https://github.com:8443/owner/repo",
        "https://user:pass@github.com/owner/repo",
        "file:///etc/passwd",
    ],
)
def test_untrusted_download_urls_are_rejected(url):
    assert not is_allowed_github_url(url)


def test_download_filename_removes_paths_and_control_characters():
    assert safe_download_filename("../../folder\\\r\\nmalware.zip") == "malware.zip"


def test_download_filename_falls_back_for_empty_names():
    assert safe_download_filename("../..", "archive.zip") == "archive.zip"


def test_download_filename_is_bounded():
    assert len(safe_download_filename("a" * 200)) == 128
