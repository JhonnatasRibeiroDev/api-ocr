import pytest

from app.domain.jobs import (
    CANCELLABLE_STATUSES,
    FINAL_STATUSES,
    InvalidTransition,
    JobStatus,
    assert_transition,
    can_transition,
    sources_allowing,
)

S = JobStatus


@pytest.mark.parametrize(
    ("source", "target"),
    [
        (S.QUEUED, S.RUNNING),
        (S.QUEUED, S.CANCELLED),
        (S.QUEUED, S.FAILED),
        (S.RUNNING, S.COMPLETED),
        (S.RUNNING, S.FAILED),
        (S.RUNNING, S.CANCELLED),
        (S.RUNNING, S.NEEDS_REVIEW),
        (S.NEEDS_REVIEW, S.COMPLETED),
        (S.NEEDS_REVIEW, S.CANCELLED),
    ],
)
def test_allowed_transitions(source: JobStatus, target: JobStatus) -> None:
    assert can_transition(source, target)
    assert_transition(source, target)


@pytest.mark.parametrize("final", sorted(FINAL_STATUSES))
def test_final_states_never_transition_again(final: JobStatus) -> None:
    for target in JobStatus:
        assert not can_transition(final, target)
        with pytest.raises(InvalidTransition):
            assert_transition(final, target)


@pytest.mark.parametrize(
    ("source", "target"),
    [
        (S.QUEUED, S.COMPLETED),  # não pula a execução
        (S.QUEUED, S.NEEDS_REVIEW),
        (S.RUNNING, S.QUEUED),  # não volta atrás
        (S.NEEDS_REVIEW, S.FAILED),
        (S.NEEDS_REVIEW, S.RUNNING),
    ],
)
def test_forbidden_transitions(source: JobStatus, target: JobStatus) -> None:
    assert not can_transition(source, target)


def test_cancellable_states_are_exactly_those_that_can_reach_cancelled() -> None:
    assert sources_allowing(S.CANCELLED) == CANCELLABLE_STATUSES


def test_only_a_queued_job_can_start() -> None:
    assert sources_allowing(S.RUNNING) == {S.QUEUED}


def test_failed_is_reachable_only_from_queued_or_running() -> None:
    assert sources_allowing(S.FAILED) == {S.QUEUED, S.RUNNING}
