"""Backward-compatible import path and adapter for legacy workers."""

from github_bot.domain.entities.download_job import JobStatus
from github_bot.workers.sqlite_worker_gateway import SQLiteWorkerJobGateway


class LegacyWorkerJobGateway(SQLiteWorkerJobGateway):
    """Preserve the pre-delivery-state contract for legacy integrations/tests."""

    async def mark_completed(self, job_id: int) -> bool:
        if await super().mark_completed(job_id):
            return True
        return await self._repository.set_status(
            job_id,
            JobStatus.COMPLETED,
            expected_status=JobStatus.RUNNING,
        )

    async def mark_failed(self, job_id: int, error: str) -> bool:
        if await super().mark_failed(job_id, error):
            return True
        return await self._repository.set_status(
            job_id,
            JobStatus.FAILED,
            expected_status=JobStatus.RUNNING,
            error=error,
        )


__all__ = ["LegacyWorkerJobGateway", "SQLiteWorkerJobGateway"]
