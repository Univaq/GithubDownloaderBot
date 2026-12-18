from contextlib import asynccontextmanager

import pytest

import repositories.job_queue as job_queue


class FakeCursor:
    def __init__(self, value=None):
        self.value = value

    async def fetchone(self):
        return self.value


class FakeDatabase:
    row_factory = None

    def __init__(self):
        self.inserted = False

    async def execute(self, query, params=()):
        normalized = " ".join(query.split())
        if normalized.startswith("SELECT * FROM selections"):
            return FakeCursor({
                "user_id": 42,
                "chat_id": 42,
                "download_url": "https://github.com/example/repo/archive/main.zip",
                "job_type": "source",
                "file_name": "repo.zip",
            })
        if normalized.startswith("SELECT COUNT(*) FROM jobs WHERE status"):
            return FakeCursor((0,))
        if "user_id = ? AND status IN" in normalized:
            return FakeCursor((job_queue.MAX_QUEUED_JOBS_PER_USER,))
        if normalized.startswith("INSERT INTO jobs"):
            self.inserted = True
        return FakeCursor()

    async def rollback(self):
        return None

    async def commit(self):
        return None


@pytest.mark.asyncio
async def test_enqueue_rejects_user_at_active_job_limit(monkeypatch):
    database = FakeDatabase()

    @asynccontextmanager
    async def fake_connect_database():
        yield database

    monkeypatch.setattr(job_queue, "connect_database", fake_connect_database)

    result = await job_queue.enqueue_selection(
        selection_id="selection-token",
        user_id=42,
    )

    assert result == -2
    assert database.inserted is False
