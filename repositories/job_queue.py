"""Deprecated compatibility wrappers around the canonical SQLite job repository.

Production code must use JobService and SQLiteJobRepository directly. These
functions remain only for older integrations and migration tests.
"""

from config import settings

from github_bot.domain.entities.download_job import JobStatus
from github_bot.domain.entities.enqueue_result import EnqueueRejection
from github_bot.infrastructure.database.sqlite_job_repository import SQLiteJobRepository
from github_bot.infrastructure.legacy_worker_payload import to_legacy_worker_payload


MAX_QUEUED_JOBS_PER_USER = 5


def _repository() -> SQLiteJobRepository:
    """Create the compatibility repository using the configured database path."""
    return SQLiteJobRepository(settings.database_path)


async def enqueue_selection(
    selection_id: str,
    user_id: int,
    queue_message_id: int | None = None,
    queue_chat_id: int | None = None,
) -> int | None:
    """Deprecated enqueue API; delegates all writes and limits to one repository."""
    result = await _repository().enqueue_selection(
        selection_id,
        user_id,
        queue_message_id,
        queue_chat_id,
        max_queue_size=settings.max_queue_size,
        max_active_per_user=MAX_QUEUED_JOBS_PER_USER,
    )
    if result.accepted:
        return result.job_id
    if result.rejection is EnqueueRejection.GLOBAL_QUEUE_FULL:
        return -1
    if result.rejection is EnqueueRejection.USER_LIMIT_REACHED:
        return -2
    return None


async def claim_next_job() -> dict | None:
    """Deprecated worker API; delegates claiming to SQLiteJobRepository."""
    job = await _repository().claim_next()
    return to_legacy_worker_payload(job) if job is not None else None


async def finish_job(job_id: int) -> bool:
    """Deprecated worker API; complete only a currently running job."""
    return await _repository().set_status(
        job_id,
        JobStatus.COMPLETED,
        expected_status=JobStatus.RUNNING,
    )


async def fail_job(job_id: int, error: str) -> bool:
    """Deprecated worker API; fail only a currently running job."""
    return await _repository().set_status(
        job_id,
        JobStatus.FAILED,
        expected_status=JobStatus.RUNNING,
        error=error,
    )


async def get_queue_size() -> int:
    """Deprecated queue-size API; delegates reads to SQLiteJobRepository."""
    return await _repository().count_queued()
