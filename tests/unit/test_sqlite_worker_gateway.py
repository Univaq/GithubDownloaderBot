import aiosqlite
import pytest

from github_bot.domain.entities.download_job import JobStatus
from github_bot.infrastructure.database.sqlite_job_repository import SQLiteJobRepository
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
async def test_mark_failed_accepts_running_state():
    repository = RecordingRepository([True])
    gateway = SQLiteWorkerJobGateway(repository)

    assert await gateway.mark_failed(9, "download failed")
    assert repository.calls == [
        (9, JobStatus.FAILED, JobStatus.RUNNING, "download failed")
    ]


@pytest.mark.asyncio
async def test_mark_failed_falls_back_to_delivering_state():
    repository = RecordingRepository([False, True])
    gateway = SQLiteWorkerJobGateway(repository)

    assert await gateway.mark_failed(11, "delivery failed")
    assert repository.calls == [
        (11, JobStatus.FAILED, JobStatus.RUNNING, "delivery failed"),
        (11, JobStatus.FAILED, JobStatus.DELIVERING, "delivery failed"),
    ]


@pytest.mark.asyncio
async def test_mark_failed_returns_false_for_unexpected_state():
    repository = RecordingRepository([False, False])
    gateway = SQLiteWorkerJobGateway(repository)

    assert not await gateway.mark_failed(12, "unexpected")
    assert repository.calls == [
        (12, JobStatus.FAILED, JobStatus.RUNNING, "unexpected"),
        (12, JobStatus.FAILED, JobStatus.DELIVERING, "unexpected"),
    ]

@pytest.mark.asyncio
async def test_mark_completed_does_not_fall_back_to_running_state():
    repository = RecordingRepository([False])
    gateway = SQLiteWorkerJobGateway(repository)

    assert not await gateway.mark_completed(10)
    assert repository.calls == [
        (10, JobStatus.COMPLETED, JobStatus.DELIVERING, None)
    ]


@pytest.mark.asyncio
async def test_production_gateway_persists_running_and_delivering_failures(tmp_path):
    database_path = tmp_path / "worker-gateway.db"
    async with aiosqlite.connect(database_path) as db:
        await db.execute(
            """
            CREATE TABLE jobs (
                id INTEGER PRIMARY KEY,
                status TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                error TEXT
            )
            """
        )
        await db.executemany(
            "INSERT INTO jobs (id, status) VALUES (?, ?)",
            [(31, "running"), (32, "delivering")],
        )
        await db.commit()

    repository = SQLiteJobRepository(database_path)
    gateway = SQLiteWorkerJobGateway(repository)

    assert await gateway.mark_failed(31, "download failed")
    assert await gateway.mark_failed(32, "delivery failed")

    async with aiosqlite.connect(database_path) as db:
        cursor = await db.execute(
            "SELECT id, status, error FROM jobs ORDER BY id"
        )
        rows = await cursor.fetchall()

    assert rows == [
        (31, "failed", "download failed"),
        (32, "failed", "delivery failed"),
    ]
