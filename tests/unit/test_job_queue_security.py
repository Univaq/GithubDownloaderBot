import pytest

import repositories.job_queue as job_queue
from github_bot.domain.entities.enqueue_result import EnqueueRejection, EnqueueResult


class FakeJobRepository:
    async def enqueue_selection(
        self,
        selection_id,
        user_id,
        queue_message_id,
        queue_chat_id,
        *,
        max_queue_size,
        max_active_per_user,
    ):
        assert selection_id == "selection-token"
        assert user_id == 42
        assert max_active_per_user == job_queue.MAX_QUEUED_JOBS_PER_USER
        return EnqueueResult.rejected(EnqueueRejection.USER_LIMIT_REACHED)


@pytest.mark.asyncio
async def test_legacy_enqueue_maps_user_limit_rejection(monkeypatch):
    monkeypatch.setattr(job_queue, "_repository", FakeJobRepository)

    result = await job_queue.enqueue_selection(
        selection_id="selection-token",
        user_id=42,
    )

    assert result == -2
