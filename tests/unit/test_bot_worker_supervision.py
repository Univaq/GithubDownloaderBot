import asyncio

import pytest

from bot import _run_polling_with_worker_supervision


@pytest.mark.asyncio
async def test_worker_crash_cancels_polling_and_propagates_error():
    stop_event = asyncio.Event()
    polling_cancelled = asyncio.Event()

    async def polling():
        try:
            await asyncio.Event().wait()
        finally:
            polling_cancelled.set()

    async def worker():
        raise RuntimeError("worker database failure")

    worker_task = asyncio.create_task(worker())

    with pytest.raises(RuntimeError, match="worker database failure"):
        await _run_polling_with_worker_supervision(
            polling(),
            worker_task,
            stop_event,
        )

    assert polling_cancelled.is_set()


@pytest.mark.asyncio
async def test_unexpected_clean_worker_exit_stops_polling():
    stop_event = asyncio.Event()
    polling_cancelled = asyncio.Event()

    async def polling():
        try:
            await asyncio.Event().wait()
        finally:
            polling_cancelled.set()

    async def worker():
        return None

    worker_task = asyncio.create_task(worker())

    with pytest.raises(RuntimeError, match="stopped unexpectedly"):
        await _run_polling_with_worker_supervision(
            polling(),
            worker_task,
            stop_event,
        )

    assert polling_cancelled.is_set()


@pytest.mark.asyncio
async def test_normal_polling_shutdown_does_not_report_worker_failure():
    stop_event = asyncio.Event()
    worker_started = asyncio.Event()

    async def polling():
        stop_event.set()

    async def worker():
        worker_started.set()
        await stop_event.wait()

    worker_task = asyncio.create_task(worker())
    await _run_polling_with_worker_supervision(
        polling(),
        worker_task,
        stop_event,
    )

    await asyncio.wait_for(worker_started.wait(), timeout=1)
    worker_task.cancel()
    await asyncio.gather(worker_task, return_exceptions=True)
