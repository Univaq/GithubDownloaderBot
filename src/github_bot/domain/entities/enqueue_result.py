"""Typed result for atomically enqueueing a download selection."""

from dataclasses import dataclass
from enum import StrEnum


class EnqueueRejection(StrEnum):
    INVALID_SELECTION = "invalid_selection"
    GLOBAL_QUEUE_FULL = "global_queue_full"
    USER_LIMIT_REACHED = "user_limit_reached"


@dataclass(frozen=True, slots=True)
class EnqueueResult:
    job_id: int | None = None
    rejection: EnqueueRejection | None = None

    def __post_init__(self) -> None:
        if (self.job_id is None) == (self.rejection is None):
            raise ValueError("an enqueue result must contain exactly one outcome")

    @property
    def accepted(self) -> bool:
        return self.job_id is not None and self.rejection is None

    @classmethod
    def queued(cls, job_id: int) -> "EnqueueResult":
        return cls(job_id=job_id)

    @classmethod
    def rejected(cls, reason: EnqueueRejection) -> "EnqueueResult":
        return cls(rejection=reason)
