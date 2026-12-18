"""Adapt the SQLite job repository to the production worker contract.

Claims and terminal state transitions are delegated to the same repository
instance, keeping the production worker on one persistence implementation.
"""

from github_bot.application.ports.job_repository import JobRepository
from github_bot.domain.entities.download_job import JobStatus
from github_bot.infrastructure.legacy_worker_payload import to_legacy_worker_payload


class SQLiteWorkerJobGateway:
    """Expose repository operations using the worker's payload contract."""

    def __init__(self, repository: JobRepository) -> None:
        self._repository = repository

    async def claim_next_payload(self) -> dict[str, object] | None:
        job = await self._repository.claim_next()
        if job is None:
            return None
        return to_legacy_worker_payload(job)

    async def mark_delivering(self, job_id: int) -> bool:
        """Persist the non-retryable delivery boundary before calling Telegram."""
        return await self._repository.set_status(
            job_id,
            JobStatus.DELIVERING,
            expected_status=JobStatus.RUNNING,
        )

    async def mark_completed(self, job_id: int) -> bool:
        """Complete only jobs whose Telegram delivery boundary was persisted."""
        return await self._repository.set_status(
            job_id,
            JobStatus.COMPLETED,
            expected_status=JobStatus.DELIVERING,
        )

    async def mark_failed(self, job_id: int, error: str) -> bool:
        """Fail only jobs in a state owned by the production worker."""
        return await self._repository.set_status(
            job_id,
            JobStatus.FAILED,
            expected_status=JobStatus.DELIVERING,
            error=error,
        )
