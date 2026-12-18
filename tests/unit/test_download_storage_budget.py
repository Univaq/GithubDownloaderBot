import asyncio
from collections import namedtuple

import pytest

from config import settings
import services.downloader as downloader


@pytest.mark.asyncio
async def test_disk_reservations_prevent_concurrent_overcommit(tmp_path, monkeypatch):
    usage = namedtuple("Usage", "total used free")
    monkeypatch.setattr(settings, "downloads_dir", tmp_path)
    monkeypatch.setattr(settings, "max_download_bytes", 49 * 1024 * 1024)
    free_bytes = {"value": 130 * 1024 * 1024}
    monkeypatch.setattr(
        downloader.shutil,
        "disk_usage",
        lambda _path: usage(
            1_000_000_000,
            1_000_000_000 - free_bytes["value"],
            free_bytes["value"],
        ),
    )
    monkeypatch.setattr(downloader, "_reserved_download_bytes", 0)
    monkeypatch.setattr(downloader, "_disk_budget_condition", asyncio.Condition())
    monkeypatch.setattr(downloader, "_disk_budget_condition", asyncio.Condition())

    await downloader.acquire_download_storage()
    assert downloader._reserved_download_bytes == 49 * 1024 * 1024

    # Simulate the active download consuming disk below the safety margin.
    free_bytes["value"] = 100 * 1024 * 1024
    waiting_reservation = asyncio.create_task(
        downloader.acquire_download_storage()
    )
    await asyncio.sleep(0)
    assert not waiting_reservation.done()

    # The first job deletes its temporary file before releasing its reservation.
    free_bytes["value"] = 130 * 1024 * 1024
    await downloader.release_download_storage()
    await waiting_reservation
    assert downloader._reserved_download_bytes == 49 * 1024 * 1024

    await downloader.release_download_storage()
    assert downloader._reserved_download_bytes == 0


@pytest.mark.asyncio
async def test_disk_reservation_released_capacity_can_be_reserved_again(
    tmp_path, monkeypatch
):
    usage = namedtuple("Usage", "total used free")
    monkeypatch.setattr(settings, "downloads_dir", tmp_path)
    monkeypatch.setattr(settings, "max_download_bytes", 32 * 1024 * 1024)
    monkeypatch.setattr(
        downloader.shutil,
        "disk_usage",
        lambda _path: usage(1_000_000_000, 800 * 1024 * 1024, 200 * 1024 * 1024),
    )
    monkeypatch.setattr(downloader, "_reserved_download_bytes", 0)
    monkeypatch.setattr(downloader, "_disk_budget_condition", asyncio.Condition())

    await asyncio.gather(
        downloader.acquire_download_storage(),
        downloader.acquire_download_storage(),
    )
    assert downloader._reserved_download_bytes == 64 * 1024 * 1024

    await downloader.release_download_storage()
    await downloader.release_download_storage()
    assert downloader._reserved_download_bytes == 0



@pytest.mark.asyncio
async def test_disk_reservation_rejects_genuinely_insufficient_free_space(
    tmp_path, monkeypatch
):
    usage = namedtuple("Usage", "total used free")
    monkeypatch.setattr(settings, "downloads_dir", tmp_path)
    monkeypatch.setattr(settings, "max_download_bytes", 49 * 1024 * 1024)
    monkeypatch.setattr(
        downloader.shutil,
        "disk_usage",
        lambda _path: usage(1_000_000_000, 990 * 1024 * 1024, 10 * 1024 * 1024),
    )
    monkeypatch.setattr(downloader, "_reserved_download_bytes", 0)
    monkeypatch.setattr(downloader, "_disk_budget_condition", asyncio.Condition())

    with pytest.raises(OSError, match="Insufficient disk space"):
        await downloader.acquire_download_storage()

    assert downloader._reserved_download_bytes == 0


@pytest.mark.asyncio
async def test_disk_reservation_is_kept_when_temp_file_deletion_fails(
    tmp_path, monkeypatch
):
    from unittest.mock import AsyncMock

    import workers.download_worker as worker

    temporary_file = tmp_path / "ghbot_stuck.tmp"
    temporary_file.write_bytes(b"still occupies disk")

    delete_mock = AsyncMock(side_effect=OSError("permission denied"))
    release_mock = AsyncMock()
    monkeypatch.setattr(worker, "delete_temp_file", delete_mock)
    monkeypatch.setattr(worker, "release_download_storage", release_mock)

    await worker._cleanup_download_storage(temporary_file, True)

    delete_mock.assert_awaited_once_with(temporary_file)
    release_mock.assert_not_awaited()
    assert temporary_file.exists()


@pytest.mark.asyncio
async def test_disk_reservation_is_released_after_temp_file_is_deleted(
    tmp_path, monkeypatch
):
    from unittest.mock import AsyncMock

    import workers.download_worker as worker

    temporary_file = tmp_path / "ghbot_removed.tmp"
    temporary_file.write_bytes(b"temporary")

    async def delete_file(path):
        path.unlink()

    release_mock = AsyncMock()
    monkeypatch.setattr(worker, "delete_temp_file", delete_file)
    monkeypatch.setattr(worker, "release_download_storage", release_mock)

    await worker._cleanup_download_storage(temporary_file, True)

    assert not temporary_file.exists()
    release_mock.assert_awaited_once_with()
