from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.core.config import settings
from app.modules.collector.request_coordinator import RedisCoordinatorUnavailable
from app.services.collector import BackfillOutcome
from app.workers import collector as collector_worker


def test_backfill_retries_transient_job_lock_failure_with_bounded_delay(monkeypatch) -> None:
    monkeypatch.setattr(settings, "COLLECTOR_ENABLED", True)
    monkeypatch.setattr(settings, "COLLECTOR_BACKFILL_ENABLED", True)

    @contextmanager
    def unavailable_lock(_name: str):
        raise RedisCoordinatorUnavailable("redis unavailable")
        yield False

    monkeypatch.setattr(collector_worker, "_job_lock", unavailable_lock)
    retry = Mock(side_effect=RuntimeError("retry scheduled"))
    monkeypatch.setattr(collector_worker.backfill_source, "retry", retry)
    collector_worker.backfill_source.push_request(retries=3)
    try:
        with pytest.raises(RuntimeError, match="retry scheduled"):
            collector_worker.backfill_source.run("alepi")
    finally:
        collector_worker.backfill_source.pop_request()

    retry.assert_called_once()
    assert retry.call_args.kwargs["countdown"] == 120
    assert retry.call_args.kwargs["max_retries"] == 3
    assert collector_worker.backfill_source.max_retries == 3


def test_backfill_schedules_continuation_for_future_retry_state(monkeypatch) -> None:
    monkeypatch.setattr(settings, "COLLECTOR_ENABLED", True)
    monkeypatch.setattr(settings, "COLLECTOR_BACKFILL_ENABLED", True)

    @contextmanager
    def acquired_lock(_name: str):
        yield True

    outcome = BackfillOutcome(
        run_id=uuid4(),
        status="partial",
        scanned_count=1,
        no_file_count=0,
        queued_fetches=0,
        has_more=True,
    )

    class FakeService:
        def backfill_source(self, *_args, **_kwargs):
            return outcome

    @contextmanager
    def service_context():
        yield FakeService()

    monkeypatch.setattr(collector_worker, "_job_lock", acquired_lock)
    monkeypatch.setattr(collector_worker, "_service", service_context)
    enqueue = Mock()
    monkeypatch.setattr(collector_worker.backfill_source, "apply_async", enqueue)

    result = collector_worker.backfill_source.run("alepi", str(outcome.run_id))

    assert result["continuation_queued"] is True
    enqueue.assert_called_once()
    assert enqueue.call_args.kwargs["countdown"] == 60
