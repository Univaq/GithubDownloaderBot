import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor
from collections import namedtuple
from types import SimpleNamespace

import pytest

import services.downloader as downloader


def patch_download_settings(monkeypatch, path, max_download_bytes):
    monkeypatch.setattr(
        downloader,
        "settings",
        SimpleNamespace(
            downloads_dir=path,
            max_download_bytes=max_download_bytes,
        ),
    )


@pytest.mark.asyncio
async def test_disk_reservations_prevent_concurrent_overcommit(tmp_path, monkeypatch):
    usage = namedtuple("Usage", "total used free")
    patch_download_settings(monkeypatch, tmp_path, 49 * 1024 * 1024)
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

    await downloader.acquire_download_storage()
    assert downloader._reserved_download_bytes == 49 * 1024 * 1024

    free_bytes["value"] = 100 * 1024 * 1024
    waiting_reservation = asyncio.create_task(downloader.acquire_download_storage())
    await asyncio.sleep(0)
    assert not waiting_reservation.done()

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
    patch_download_settings(monkeypatch, tmp_path, 32 * 1024 * 1024)
    monkeypatch.setattr(
        downloader.shutil,
        "disk_usage",
        lambda _path: usage(1_000_000_000, 800 * 1024 * 1024, 200 * 1024 * 1024),
    )
    monkeypatch.setattr(downloader, "_reserved_download_bytes", 0)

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
    patch_download_settings(monkeypatch, tmp_path, 49 * 1024 * 1024)
    monkeypatch.setattr(
        downloader.shutil,
        "disk_usage",
        lambda _path: usage(1_000_000_000, 990 * 1024 * 1024, 10 * 1024 * 1024),
    )
    monkeypatch.setattr(downloader, "_reserved_download_bytes", 0)

    with pytest.raises(OSError, match="Insufficient disk space"):
        await downloader.acquire_download_storage()
    assert downloader._reserved_download_bytes == 0



def test_disk_reservation_accounting_is_atomic_across_threads(
    tmp_path, monkeypatch
):
    patch_download_settings(monkeypatch, tmp_path, 49 * 1024 * 1024)
    monkeypatch.setattr(downloader, "_reserved_download_bytes", 0)

    reservation = 49 * 1024 * 1024
    required = reservation + downloader.DISK_SAFETY_MARGIN_BYTES
    free = required + 1

    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(
            executor.map(
                lambda _index: downloader._try_reserve_download_bytes(
                    reservation,
                    required,
                    free,
                ),
                range(8),
            )
        )

    assert sum(results) == 1
    assert downloader._reserved_download_bytes == reservation
    assert downloader._release_reserved_download_bytes(reservation)
    assert downloader._reserved_download_bytes == 0



@pytest.mark.asyncio
async def test_low_disk_wait_recovers_when_other_event_loop_releases_reservation(
    tmp_path, monkeypatch
):
    usage = namedtuple("Usage", "total used free")
    reservation = 49 * 1024 * 1024
    required = reservation + downloader.DISK_SAFETY_MARGIN_BYTES
    patch_download_settings(monkeypatch, tmp_path, reservation)
    monkeypatch.setattr(downloader, "_reserved_download_bytes", 0)
    monkeypatch.setattr(
        downloader.shutil,
        "disk_usage",
        lambda _path: usage(
            1_000_000_000,
            990 * 1024 * 1024,
            10 * 1024 * 1024,
        ),
    )
    assert downloader._try_reserve_download_bytes(
        reservation,
        required,
        required + reservation,
    )

    waiter_started = threading.Event()

    def run_waiter():
        async def wait_for_capacity():
            waiter_started.set()
            with pytest.raises(OSError, match="Insufficient disk space"):
                await downloader.acquire_download_storage()

        asyncio.run(wait_for_capacity())

    loop = asyncio.get_running_loop()
    waiter = loop.run_in_executor(None, run_waiter)
    assert await asyncio.to_thread(waiter_started.wait, 2)

    # Simulate a release in another event loop: no notification reaches the
    # waiter's loop-local Condition, so it must periodically recheck capacity.
    assert downloader._release_reserved_download_bytes(reservation)
    await asyncio.wait_for(waiter, timeout=3)
    assert downloader._reserved_download_bytes == 0



def test_disk_reservation_underflow_does_not_clear_other_reservations(
    tmp_path, monkeypatch
):
    reservation = 32 * 1024 * 1024
    patch_download_settings(monkeypatch, tmp_path, reservation)
    monkeypatch.setattr(downloader, "_reserved_download_bytes", reservation)

    assert not downloader._release_reserved_download_bytes(reservation + 1)
    assert downloader._reserved_download_bytes == reservation

    assert downloader._release_reserved_download_bytes(reservation)
    assert downloader._reserved_download_bytes == 0
