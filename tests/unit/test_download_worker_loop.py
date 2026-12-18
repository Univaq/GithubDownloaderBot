import asyncio

import aiosqlite
from unittest.mock import AsyncMock

import pytest

import workers.download_worker as worker
import workers.legacy_worker_persistence as legacy_persistence


@pytest.mark.asyncio
async def test_worker_loop_marks_successful_job_completed(monkeypatch):
    job = {"id": 12, "chat_id": 34, "repo_url": "https://example.test/repo.zip"}
    stop_event = asyncio.Event()
    bot = AsyncMock()

    monkeypatch.setattr(legacy_persistence, "claim_next_job", AsyncMock(return_value=job))
    process = AsyncMock()
    monkeypatch.setattr(worker, "process_download_job", process)

    async def finish(job_id):
        assert job_id == 12
        stop_event.set()
        return True

    finish_mock = AsyncMock(side_effect=finish)
    monkeypatch.setattr(legacy_persistence, "finish_job", finish_mock)

    await worker.worker_loop(bot, stop_event, job_gateway=legacy_persistence.LegacyWorkerPersistence())

    process.assert_awaited_once_with(bot, job)
    finish_mock.assert_awaited_once_with(12)
    legacy_persistence.claim_next_job.assert_awaited_once()


@pytest.mark.asyncio
async def test_worker_loop_marks_processing_failure_and_notifies_user(monkeypatch):
    job = {"id": 13, "chat_id": 35, "repo_url": "https://example.test/broken.zip"}
    stop_event = asyncio.Event()
    bot = AsyncMock()

    monkeypatch.setattr(legacy_persistence, "claim_next_job", AsyncMock(return_value=job))
    monkeypatch.setattr(
        worker,
        "process_download_job",
        AsyncMock(side_effect=RuntimeError("download failed")),
    )

    async def fail(job_id, error):
        assert job_id == 13
        assert error == "Download failed (RuntimeError)."
        stop_event.set()
        return True

    fail_mock = AsyncMock(side_effect=fail)
    finish_mock = AsyncMock(return_value=True)
    monkeypatch.setattr(legacy_persistence, "fail_job", fail_mock)
    monkeypatch.setattr(legacy_persistence, "finish_job", finish_mock)

    await worker.worker_loop(bot, stop_event, job_gateway=legacy_persistence.LegacyWorkerPersistence())

    fail_mock.assert_awaited_once_with(13, "Download failed (RuntimeError).")
    bot.send_message.assert_awaited_once_with(
        chat_id=35,
        text="We couldn’t complete your download. Please try again in a moment.",
    )
    finish_mock.assert_not_awaited()



@pytest.mark.asyncio
async def test_worker_loop_stops_cleanly_when_idle(monkeypatch):
    stop_event = asyncio.Event()
    bot = AsyncMock()

    async def claim_nothing():
        stop_event.set()
        return None

    claim_mock = AsyncMock(side_effect=claim_nothing)
    monkeypatch.setattr(legacy_persistence, "claim_next_job", claim_mock)
    process_mock = AsyncMock()
    monkeypatch.setattr(worker, "process_download_job", process_mock)

    await worker.worker_loop(bot, stop_event, job_gateway=legacy_persistence.LegacyWorkerPersistence())

    claim_mock.assert_awaited_once_with()
    process_mock.assert_not_awaited()
    bot.send_message.assert_not_awaited()


@pytest.mark.asyncio
async def test_worker_loop_survives_failure_to_persist_failed_status(monkeypatch):
    job = {"id": 14, "chat_id": 36, "repo_url": "https://example.test/error.zip"}
    stop_event = asyncio.Event()
    bot = AsyncMock()

    async def notify_and_stop(**kwargs):
        stop_event.set()

    bot.send_message.side_effect = notify_and_stop
    monkeypatch.setattr(legacy_persistence, "claim_next_job", AsyncMock(return_value=job))
    monkeypatch.setattr(
        worker,
        "process_download_job",
        AsyncMock(side_effect=RuntimeError("network error")),
    )
    fail_mock = AsyncMock(side_effect=RuntimeError("database unavailable"))
    monkeypatch.setattr(legacy_persistence, "fail_job", fail_mock)
    finish_mock = AsyncMock()
    monkeypatch.setattr(legacy_persistence, "finish_job", finish_mock)

    await worker.worker_loop(bot, stop_event, job_gateway=legacy_persistence.LegacyWorkerPersistence())

    fail_mock.assert_awaited_once_with(14, "Download failed (RuntimeError).")
    bot.send_message.assert_awaited_once_with(
        chat_id=36,
        text="We couldn’t complete your download. Please try again in a moment.",
    )
    finish_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_worker_loop_does_not_retry_job_when_completion_status_is_not_saved(
    monkeypatch,
):
    job = {"id": 15, "chat_id": 37, "repo_url": "https://example.test/repo.zip"}
    stop_event = asyncio.Event()
    bot = AsyncMock()

    monkeypatch.setattr(legacy_persistence, "claim_next_job", AsyncMock(return_value=job))
    process_mock = AsyncMock()
    monkeypatch.setattr(worker, "process_download_job", process_mock)

    async def finish_and_stop(job_id):
        assert job_id == 15
        stop_event.set()
        return False

    finish_mock = AsyncMock(side_effect=finish_and_stop)
    fail_mock = AsyncMock()
    monkeypatch.setattr(legacy_persistence, "finish_job", finish_mock)
    monkeypatch.setattr(legacy_persistence, "fail_job", fail_mock)

    await worker.worker_loop(bot, stop_event, job_gateway=legacy_persistence.LegacyWorkerPersistence())

    process_mock.assert_awaited_once_with(bot, job)
    finish_mock.assert_awaited_once_with(15)
    fail_mock.assert_not_awaited()
    bot.send_message.assert_not_awaited()


@pytest.mark.asyncio
async def test_worker_loop_does_not_retry_when_saving_completion_raises(monkeypatch):
    job = {"id": 16, "chat_id": 38, "repo_url": "https://example.test/repo.zip"}
    stop_event = asyncio.Event()
    bot = AsyncMock()

    monkeypatch.setattr(legacy_persistence, "claim_next_job", AsyncMock(return_value=job))
    process_mock = AsyncMock()
    monkeypatch.setattr(worker, "process_download_job", process_mock)

    async def fail_to_save_completion(job_id):
        assert job_id == 16
        stop_event.set()
        raise RuntimeError("database unavailable")

    finish_mock = AsyncMock(side_effect=fail_to_save_completion)
    monkeypatch.setattr(legacy_persistence, "finish_job", finish_mock)
    fail_mock = AsyncMock()
    monkeypatch.setattr(legacy_persistence, "fail_job", fail_mock)

    await worker.worker_loop(bot, stop_event, job_gateway=legacy_persistence.LegacyWorkerPersistence())

    process_mock.assert_awaited_once_with(bot, job)
    finish_mock.assert_awaited_once_with(16)
    fail_mock.assert_not_awaited()
    bot.send_message.assert_not_awaited()
    legacy_persistence.claim_next_job.assert_awaited_once_with()



@pytest.mark.asyncio
async def test_worker_loop_uses_injected_gateway_for_claim_and_completion(monkeypatch):
    job = {"id": 17, "chat_id": 39, "repo_url": "https://example.test/repo.zip"}
    stop_event = asyncio.Event()
    bot = AsyncMock()

    class Gateway:
        def __init__(self):
            self.claim_calls = 0
            self.completed = []

        async def claim_next_payload(self):
            self.claim_calls += 1
            return job

        async def mark_completed(self, job_id):
            self.completed.append(job_id)
            stop_event.set()
            return True

        async def mark_failed(self, job_id, error):
            raise AssertionError("failure transition must not be used")

    gateway = Gateway()
    process_mock = AsyncMock()
    monkeypatch.setattr(worker, "process_download_job", process_mock)
    legacy_claim = AsyncMock(side_effect=AssertionError("legacy claim used"))
    legacy_finish = AsyncMock(side_effect=AssertionError("legacy finish used"))
    monkeypatch.setattr(legacy_persistence, "claim_next_job", legacy_claim)
    monkeypatch.setattr(legacy_persistence, "finish_job", legacy_finish)

    await worker.worker_loop(bot, stop_event, job_gateway=gateway)

    process_mock.assert_awaited_once_with(bot, job)
    assert gateway.claim_calls == 1
    assert gateway.completed == [17]
    legacy_claim.assert_not_awaited()
    legacy_finish.assert_not_awaited()


@pytest.mark.asyncio
async def test_worker_loop_uses_injected_gateway_for_failure(monkeypatch):
    job = {"id": 18, "chat_id": 40, "repo_url": "https://example.test/broken.zip"}
    stop_event = asyncio.Event()
    bot = AsyncMock()

    class Gateway:
        async def claim_next_payload(self):
            return job

        async def mark_completed(self, job_id):
            raise AssertionError("completion transition must not be used")

        async def mark_failed(self, job_id, error):
            assert job_id == 18
            assert error == "Download failed (RuntimeError)."
            stop_event.set()
            return True

    monkeypatch.setattr(
        worker,
        "process_download_job",
        AsyncMock(side_effect=RuntimeError("gateway path failed")),
    )
    legacy_claim = AsyncMock(side_effect=AssertionError("legacy claim used"))
    legacy_fail = AsyncMock(side_effect=AssertionError("legacy failure used"))
    monkeypatch.setattr(legacy_persistence, "claim_next_job", legacy_claim)
    monkeypatch.setattr(legacy_persistence, "fail_job", legacy_fail)

    await worker.worker_loop(bot, stop_event, job_gateway=Gateway())

    legacy_claim.assert_not_awaited()
    legacy_fail.assert_not_awaited()
    bot.send_message.assert_awaited_once_with(
        chat_id=40,
        text="We couldn’t complete your download. Please try again in a moment.",
    )



@pytest.mark.asyncio
async def test_worker_loop_does_not_mark_injected_gateway_job_failed_when_completion_save_raises(
    monkeypatch,
):
    job = {"id": 19, "chat_id": 41, "repo_url": "https://example.test/repo.zip"}
    stop_event = asyncio.Event()
    bot = AsyncMock()

    class Gateway:
        async def claim_next_payload(self):
            return job

        async def mark_completed(self, job_id):
            assert job_id == 19
            stop_event.set()
            raise RuntimeError("completion store unavailable")

        async def mark_failed(self, job_id, error):
            raise AssertionError("must not convert completion-save failure to job failure")

    process_mock = AsyncMock()
    monkeypatch.setattr(worker, "process_download_job", process_mock)
    legacy_claim = AsyncMock(side_effect=AssertionError("legacy claim used"))
    legacy_finish = AsyncMock(side_effect=AssertionError("legacy finish used"))
    legacy_fail = AsyncMock(side_effect=AssertionError("legacy failure used"))
    monkeypatch.setattr(legacy_persistence, "claim_next_job", legacy_claim)
    monkeypatch.setattr(legacy_persistence, "finish_job", legacy_finish)
    monkeypatch.setattr(legacy_persistence, "fail_job", legacy_fail)

    await worker.worker_loop(bot, stop_event, job_gateway=Gateway())

    process_mock.assert_awaited_once_with(bot, job)
    legacy_claim.assert_not_awaited()
    legacy_finish.assert_not_awaited()
    legacy_fail.assert_not_awaited()
    bot.send_message.assert_not_awaited()


@pytest.mark.asyncio
async def test_worker_loop_observes_unexpected_task_base_exception(
    monkeypatch, caplog
):
    stop_event = asyncio.Event()
    bot = AsyncMock()
    job = {"id": 23, "chat_id": 45, "repo_url": "https://github.com/example/repo.zip"}

    class FatalJobError(BaseException):
        pass

    class Gateway:
        def __init__(self):
            self.claim_count = 0

        async def claim_next_payload(self):
            self.claim_count += 1
            if self.claim_count == 1:
                return job
            stop_event.set()
            return None

        async def mark_completed(self, job_id):
            raise AssertionError("unexpected task must not complete")

        async def mark_failed(self, job_id, error):
            raise AssertionError("unexpected task must not be handled as normal failure")

    async def crash(_bot, _gateway, _job):
        raise FatalJobError("unexpected fatal task exit")

    monkeypatch.setattr(worker, "_run_claimed_job", crash)

    with caplog.at_level("ERROR", logger=worker.__name__):
        await worker.worker_loop(bot, stop_event, job_gateway=Gateway())

    assert "Download job task terminated unexpectedly" in caplog.text
    assert "unexpected fatal task exit" in caplog.text


@pytest.mark.asyncio
async def test_worker_loop_waits_for_claimed_jobs_before_shutdown(monkeypatch):
    stop_event = asyncio.Event()
    bot = AsyncMock()
    started = asyncio.Event()
    release = asyncio.Event()
    job = {
        "id": 20,
        "chat_id": 42,
        "repo_url": "https://github.com/example/repo/archive/main.zip",
    }

    class Gateway:
        def __init__(self):
            self.claim_count = 0
            self.completed = []

        async def claim_next_payload(self):
            self.claim_count += 1
            if self.claim_count == 1:
                return job
            return None

        async def mark_completed(self, job_id):
            self.completed.append(job_id)
            return True

        async def mark_failed(self, job_id, error):
            raise AssertionError("job should complete successfully")

    async def process(_bot, _job):
        started.set()
        await release.wait()

    gateway = Gateway()
    monkeypatch.setattr(worker, "process_download_job", process)

    async def run_worker():
        await worker.worker_loop(bot, stop_event, job_gateway=gateway)

    task = asyncio.create_task(run_worker())
    await asyncio.wait_for(started.wait(), timeout=1)
    stop_event.set()
    await asyncio.sleep(0)
    assert not task.done()

    release.set()
    await asyncio.wait_for(task, timeout=1)

    assert gateway.completed == [20]
    assert gateway.claim_count == 1



@pytest.mark.asyncio
async def test_worker_loop_cancels_stalled_jobs_after_shutdown_grace_and_marks_failed(
    monkeypatch,
):
    stop_event = asyncio.Event()
    bot = AsyncMock()
    started = asyncio.Event()
    job = {
        "id": 21,
        "chat_id": 43,
        "repo_url": "https://github.com/example/repo/archive/main.zip",
    }

    class Gateway:
        def __init__(self):
            self.claim_count = 0
            self.failed = []

        async def claim_next_payload(self):
            self.claim_count += 1
            return job if self.claim_count == 1 else None

        async def mark_completed(self, job_id):
            raise AssertionError("cancelled job must not be completed")

        async def mark_failed(self, job_id, error):
            self.failed.append((job_id, error))
            return True

    async def stalled_process(_bot, _job):
        started.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(worker, "WORKER_SHUTDOWN_GRACE_SECONDS", 0.01)
    monkeypatch.setattr(worker, "process_download_job", stalled_process)
    gateway = Gateway()
    task = asyncio.create_task(
        worker.worker_loop(bot, stop_event, job_gateway=gateway)
    )
    await asyncio.wait_for(started.wait(), timeout=1)
    stop_event.set()
    await asyncio.wait_for(task, timeout=1)

    assert gateway.failed == [
        (21, "Download interrupted during worker shutdown.")
    ]
    assert gateway.claim_count == 1



@pytest.mark.asyncio
async def test_worker_persists_delivery_boundary_before_processing_returns(monkeypatch):
    stop_event = asyncio.Event()
    bot = AsyncMock()
    events = []
    job = {
        "id": 22,
        "chat_id": 44,
        "repo_url": "https://github.com/example/repo/archive/main.zip",
    }

    class Gateway:
        async def claim_next_payload(self):
            return job

        async def mark_delivering(self, job_id):
            events.append(("delivering", job_id))
            return True

        async def mark_completed(self, job_id):
            events.append(("completed", job_id))
            stop_event.set()
            return True

        async def mark_failed(self, job_id, error):
            raise AssertionError("job should complete")

    async def process(_bot, claimed_job):
        assert await claimed_job["_mark_delivering"]()
        events.append(("telegram-request", claimed_job["id"]))

    monkeypatch.setattr(worker, "process_download_job", process)
    await worker.worker_loop(bot, stop_event, job_gateway=Gateway())

    assert events == [
        ("delivering", 22),
        ("telegram-request", 22),
        ("completed", 22),
    ]



@pytest.mark.asyncio
async def test_worker_loop_recovers_after_transient_sqlite_claim_lock(monkeypatch, caplog):
    stop_event = asyncio.Event()
    bot = AsyncMock()

    class Gateway:
        def __init__(self):
            self.claim_count = 0

        async def claim_next_payload(self):
            self.claim_count += 1
            if self.claim_count == 1:
                raise aiosqlite.OperationalError("database is locked")
            stop_event.set()
            return None

    gateway = Gateway()
    with caplog.at_level("ERROR", logger=worker.__name__):
        await worker.worker_loop(bot, stop_event, job_gateway=gateway)

    assert gateway.claim_count == 2
    assert "Could not claim the next download job" in caplog.text
