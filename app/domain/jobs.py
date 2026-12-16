"""Máquina de estados do job. Pura: sem banco, sem framework."""

from enum import StrEnum


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    NEEDS_REVIEW = "needs_review"


# Um job é uma execução. Reprocessar cria outro job, então estados finais não voltam atrás.
_TRANSITIONS: dict[JobStatus, frozenset[JobStatus]] = {
    JobStatus.QUEUED: frozenset({JobStatus.RUNNING, JobStatus.CANCELLED, JobStatus.FAILED}),
    JobStatus.RUNNING: frozenset(
        {JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED, JobStatus.NEEDS_REVIEW}
    ),
    JobStatus.NEEDS_REVIEW: frozenset({JobStatus.COMPLETED, JobStatus.CANCELLED}),
    JobStatus.COMPLETED: frozenset(),
    JobStatus.FAILED: frozenset(),
    JobStatus.CANCELLED: frozenset(),
}

FINAL_STATUSES = frozenset({JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED})
CANCELLABLE_STATUSES = frozenset({JobStatus.QUEUED, JobStatus.RUNNING, JobStatus.NEEDS_REVIEW})


class InvalidTransition(Exception):
    def __init__(self, source: JobStatus, target: JobStatus) -> None:
        super().__init__(f"transição inválida: {source.value} -> {target.value}")
        self.source = source
        self.target = target


def can_transition(source: JobStatus, target: JobStatus) -> bool:
    return target in _TRANSITIONS[source]


def sources_allowing(target: JobStatus) -> frozenset[JobStatus]:
    """Estados de origem a partir dos quais `target` é alcançável (usado no UPDATE condicional)."""
    return frozenset(s for s, targets in _TRANSITIONS.items() if target in targets)


def assert_transition(source: JobStatus, target: JobStatus) -> None:
    if not can_transition(source, target):
        raise InvalidTransition(source, target)
