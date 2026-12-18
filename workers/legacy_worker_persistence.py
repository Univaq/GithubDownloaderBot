"""Deprecated adapter for tests and external legacy worker integrations."""

from repositories.job_queue import claim_next_job, fail_job, finish_job


class LegacyWorkerPersistence:
    """Compatibility adapter; production must inject SQLiteWorkerJobGateway."""

    async def claim_next_payload(self) -> dict[str, object] | None:
        return await claim_next_job()

    async def mark_completed(self, job_id: int) -> bool:
        return await finish_job(job_id)

    async def mark_failed(self, job_id: int, error: str) -> bool:
        return await fail_job(job_id, error)
