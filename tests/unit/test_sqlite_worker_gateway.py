import pytest

from github_bot.domain.entities.download_job import JobStatus
from github_bot.workers.sqlite_worker_gateway import SQLiteWorkerJobGateway


class RecordingRepository:
    def __init__(self, results=None):
        self.calls = []
        self.results = list(results or [True])

    async def set_status(
        self, job_id, status, *, expected_status, error=None
    ):
        self.calls.append((job_id, status, expected_status, error))
        return self.results.pop(0)


@pytest.mark.asyncio
async def test_mark_delivering_requires_running_state():
    repository = RecordingRepository()
    gateway = SQLiteWorkerJobGateway(repository)

    assert await gateway.mark_delivering(7)
    assert repository.calls == [
        (7, JobStatus.DELIVERING, JobStatus.RUNNING, None)
    ]


@pytest.mark.asyncio
async def test_mark_completed_accepts_delivery_state():
    repository = RecordingRepository([True])
    gateway = SQLiteWorkerJobGateway(repository)

    assert await gateway.mark_completed(8)
    assert repository.calls == [
        (8, JobStatus.COMPLETED, JobStatus.DELIVERING, None)
    ]


@pytest.mark.asyncio
async def test_mark_failed_accepts_delivery_state():
    repository = RecordingRepository([True])
    gateway = SQLiteWorkerJobGateway(repository)

    assert await gateway.mark_failed(9, "ambiguous send")
    assert repository.calls == [
        (9, JobStatus.FAILED, JobStatus.DELIVERING, "ambiguous send")
    ]

@pytest.mark.asyncio
async def test_mark_completed_does_not_fall_back_to_running_state():
    repository = RecordingRepository([False])
    gateway = SQLiteWorkerJobGateway(repository)

    assert not await gateway.mark_completed(10)
    assert repository.calls == [
        (10, JobStatus.COMPLETED, JobStatus.DELIVERING, None)
    ]
