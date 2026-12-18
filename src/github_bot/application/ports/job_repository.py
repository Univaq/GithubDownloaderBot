"""Persistence contract for download jobs."""

from typing import Protocol

from github_bot.domain.entities.download_job import DownloadJob, JobStatus
from github_bot.domain.entities.enqueue_result import EnqueueResult


class JobRepository(Protocol):
    async def get_by_id(self, job_id: int) -> DownloadJob | None: ...

    async def enqueue_selection(
        self,
        selection_id: str,
        user_id: int,
        queue_message_id: int | None,
        queue_chat_id: int | None,
        *,
        max_queue_size: int,
        max_active_per_user: int,
    ) -> EnqueueResult: ...

    async def claim_next(self) -> DownloadJob | None: ...

    async def set_status(
        self,
        job_id: int,
        status: JobStatus,
        *,
        expected_status: JobStatus,
        error: str | None = None,
    ) -> bool: ...

    async def count_queued(self) -> int: ...
