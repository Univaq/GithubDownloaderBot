import os
import time
from types import SimpleNamespace

import pytest

import bot
from bot import cleanup_temporary_files


@pytest.fixture
def isolated_downloads_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(
        bot,
        "settings",
        SimpleNamespace(downloads_dir=tmp_path),
    )
    return tmp_path


@pytest.mark.asyncio
async def test_cleanup_removes_only_old_bot_temporary_files(isolated_downloads_dir):
    tmp_path = isolated_downloads_dir
    stale_file = tmp_path / "ghbot_stale.tmp"
    recent_file = tmp_path / "ghbot_recent.tmp"
    unrelated_file = tmp_path / "other.tmp"

    stale_file.write_bytes(b"stale")
    recent_file.write_bytes(b"recent")
    unrelated_file.write_bytes(b"keep")
    old_timestamp = time.time() - 8 * 24 * 60 * 60
    os.utime(stale_file, (old_timestamp, old_timestamp))

    removed = await cleanup_temporary_files(
        older_than_seconds=7 * 24 * 60 * 60,
    )

    assert removed == 1
    assert not stale_file.exists()
    assert recent_file.exists()
    assert unrelated_file.exists()


@pytest.mark.asyncio
async def test_startup_cleanup_removes_all_bot_temp_files_but_not_symlinks(
    isolated_downloads_dir,
):
    tmp_path = isolated_downloads_dir
    temporary_file = tmp_path / "ghbot_leftover.tmp"
    unrelated_file = tmp_path / "notes.txt"
    temporary_file.write_bytes(b"leftover")
    unrelated_file.write_text("keep")

    symlink = tmp_path / "ghbot_link.tmp"
    try:
        symlink.symlink_to(unrelated_file)
    except (NotImplementedError, OSError):
        pytest.skip("Symlinks are not supported in this environment")

    removed = await cleanup_temporary_files()

    assert removed == 1
    assert not temporary_file.exists()
    assert unrelated_file.exists()
    assert symlink.is_symlink()
