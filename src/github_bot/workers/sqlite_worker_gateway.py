"""Adapt the SQLite job repository to the download worker payload contract.

Claims and terminal state transitions are delegated to the same repository
instance, keeping the production worker on one persistence implementation.
"""

from github_bot.application.ports.job_repository import JobRepository
from github_bot.domain.entities.download_job import JobStatus
from github_bot.infrastructure.legacy_worker_payload import to_legacy_worker_payload


class SQLiteWorkerJobGateway:
    """Expose repository operations using the legacy worker's payload contract."""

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
        # RUNNING remains accepted for compatibility with non-production test
        # gateways; the SQLite production path transitions through DELIVERING.
        # Production completion is valid only after the durable delivery
        # boundary. Falling back to RUNNING could mark a job completed even
        # when the Telegram delivery transition was never persisted.
        return await self._repository.set_status(
            job_id,
            JobStatus.COMPLETED,
            expected_status=JobStatus.DELIVERING,
        )

    async def mark_failed(self, job_id: int, error: str) -> bool:
        return await self._repository.set_status(
            job_id,
            JobStatus.FAILED,
            expected_status=JobStatus.DELIVERING,
            error=error,
        ) or await self._repository.set_status(
            job_id,
            JobStatus.FAILED,
            expected_status=JobStatus.RUNNING,
            error=error,
        )

