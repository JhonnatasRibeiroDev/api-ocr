"""Low-cardinality collection metrics derived from shared PostgreSQL state."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta, timezone
from typing import Any

from prometheus_client import CollectorRegistry, REGISTRY, generate_latest
from prometheus_client.core import GaugeMetricFamily
from sqlalchemy import Engine, func, select

import redis

from app.core.config import settings
from app.models.source import CollectionRun
from app.modules.collector.request_coordinator import RedisPortalCoordinator

RUN_TYPES = ("discover", "fetch", "reconcile", "backfill", "revalidate")
RUN_STATUSES = ("queued", "running", "succeeded", "partial", "failed", "cancelled", "skipped")
PORTAL_RUN_TYPES = ("discover", "reconcile", "backfill", "revalidate")
_TERMINAL_STATUSES = tuple(status for status in RUN_STATUSES if status not in {"queued", "running"})
_SUCCESS_STATUSES = ("succeeded", "partial")


class _ApplicationRegistry:
    """Expose existing HTTP/process metrics in a per-request registry."""

    def collect(self) -> Iterable[Any]:
        return REGISTRY.collect()


class CollectionMetrics:
    """Read bounded collection aggregates from PostgreSQL at scrape time."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def collect(self) -> Iterable[Any]:
        available = GaugeMetricFamily(
            "argos_collector_metrics_available",
            "Whether collection metrics could be read from PostgreSQL (1=yes, 0=no).",
        )
        try:
            with self.engine.connect() as connection:
                run_counts = connection.execute(
                    select(CollectionRun.run_type, CollectionRun.status, func.count()).group_by(
                        CollectionRun.run_type, CollectionRun.status
                    )
                ).all()
                since = datetime.now(timezone.utc) - timedelta(hours=24)
                recent_counts = connection.execute(
                    select(CollectionRun.run_type, CollectionRun.status, func.count())
                    .where(
                        CollectionRun.started_at >= since,
                        CollectionRun.status.in_(_TERMINAL_STATUSES),
                    )
                    .group_by(CollectionRun.run_type, CollectionRun.status)
                ).all()
                successful_runs = connection.execute(
                    select(CollectionRun.run_type, func.max(CollectionRun.finished_at))
                    .where(CollectionRun.status == "succeeded")
                    .group_by(CollectionRun.run_type)
                ).all()
                latest_runs = {
                    run_type: connection.execute(
                        select(
                            CollectionRun.status,
                            CollectionRun.finished_at,
                            CollectionRun.http_status,
                        )
                        .where(
                            CollectionRun.run_type == run_type,
                            CollectionRun.status.in_(("succeeded", "partial", "failed")),
                            CollectionRun.finished_at.is_not(None),
                        )
                        .order_by(CollectionRun.finished_at.desc())
                        .limit(1)
                    ).first()
                    for run_type in PORTAL_RUN_TYPES
                }
        except Exception:
            # Keep the scrape available and reveal only that the DB query failed.
            available.add_metric([], 0)
            yield available
            return

        available.add_metric([], 1)
        yield available

        totals = GaugeMetricFamily(
            "argos_collection_runs",
            "Number of persisted collection runs by bounded type and status.",
            labels=["run_type", "status"],
        )
        counts = {
            (_bounded_label(run_type, RUN_TYPES), _bounded_label(status, RUN_STATUSES)): int(count)
            for run_type, status, count in run_counts
        }
        for run_type in RUN_TYPES:
            for status in RUN_STATUSES:
                totals.add_metric([run_type, status], counts.get((run_type, status), 0))
        yield totals

        recent = {
            (_bounded_label(run_type, RUN_TYPES), _bounded_label(status, RUN_STATUSES)): int(count)
            for run_type, status, count in recent_counts
        }
        success_timestamps = {
            _bounded_label(run_type, RUN_TYPES): finished_at.timestamp()
            for run_type, finished_at in successful_runs
            if finished_at is not None
        }
        success_ratio = GaugeMetricFamily(
            "argos_collection_success_ratio_24h",
            "Fraction of completed collection runs with succeeded status in the last 24 hours.",
            labels=["run_type"],
        )
        last_success = GaugeMetricFamily(
            "argos_collection_last_success_timestamp_seconds",
            "Unix timestamp of the most recent succeeded collection run.",
            labels=["run_type"],
        )
        for run_type in RUN_TYPES:
            denominator = sum(recent.get((run_type, status), 0) for status in _TERMINAL_STATUSES)
            succeeded = recent.get((run_type, "succeeded"), 0)
            success_ratio.add_metric([run_type], succeeded / denominator if denominator else 0.0)
            last_success.add_metric([run_type], success_timestamps.get(run_type, 0.0))
        yield success_ratio
        yield last_success

        portal_up = GaugeMetricFamily(
            "argos_portal_up",
            "Whether the latest persisted portal listing run succeeded or was partial.",
        )
        portal_last_run = GaugeMetricFamily(
            "argos_portal_last_run_timestamp_seconds",
            "Unix timestamp of the latest completed portal listing run.",
            labels=["run_type"],
        )
        portal_status = GaugeMetricFamily(
            "argos_portal_last_run_status",
            "One-hot status of the latest completed portal listing run.",
            labels=["run_type", "status"],
        )
        latest_portal_run = max(
            ((run_type, row) for run_type, row in latest_runs.items() if row is not None),
            key=lambda item: item[1].finished_at,
            default=None,
        )
        portal_ok = False
        for run_type in PORTAL_RUN_TYPES:
            row = latest_runs[run_type]
            if row is None:
                portal_last_run.add_metric([run_type], 0)
                for status in RUN_STATUSES:
                    portal_status.add_metric([run_type, status], 0)
                continue
            portal_last_run.add_metric([run_type], row.finished_at.timestamp())
            for status in RUN_STATUSES:
                portal_status.add_metric([run_type, status], int(status == row.status))
        if latest_portal_run is not None:
            _, row = latest_portal_run
            portal_ok = row.status in _SUCCESS_STATUSES and not (
                row.http_status is not None and row.http_status >= 400
            )
        portal_up.add_metric([], int(portal_ok))
        yield portal_up
        yield portal_last_run
        yield portal_status


class PortalCircuitMetrics:
    """Expose only the shared Redis breaker bit with a short scrape timeout."""

    def __init__(self, redis_url: str, *, timeout_seconds: float = 0.25) -> None:
        self.redis_url = redis_url
        self.timeout_seconds = timeout_seconds

    def collect(self) -> Iterable[Any]:
        available = GaugeMetricFamily(
            "argos_portal_circuit_metrics_available",
            "Whether the shared portal circuit state could be read from Redis.",
        )
        session_renewals_available = GaugeMetricFamily(
            "argos_portal_session_renewals_available",
            "Whether persisted portal session renewal counts are available (currently no).",
        )
        session_renewals_available.add_metric([], 0)
        try:
            client = redis.Redis.from_url(
                self.redis_url,
                socket_connect_timeout=self.timeout_seconds,
                socket_timeout=self.timeout_seconds,
            )
            try:
                circuit_open = RedisPortalCoordinator(client).circuit_is_open()
            finally:
                client.close()
        except Exception:
            # No stale or guessed circuit value is exported when Redis is unreadable.
            available.add_metric([], 0)
            yield available
            yield session_renewals_available
            return

        available.add_metric([], 1)
        circuit = GaugeMetricFamily(
            "argos_portal_circuit_open",
            "Whether the shared portal circuit is currently open (1=open, 0=closed).",
        )
        circuit.add_metric([], int(circuit_open))
        yield available
        yield circuit
        yield session_renewals_available


def _bounded_label(value: str, allowed: tuple[str, ...]) -> str:
    return value if value in allowed else "other"


def render_metrics(engine: Engine, *, redis_url: str | None = None) -> bytes:
    """Render normal process metrics plus Postgres-backed collector metrics."""
    registry = CollectorRegistry(auto_describe=False)
    registry.register(_ApplicationRegistry())
    registry.register(CollectionMetrics(engine))
    registry.register(PortalCircuitMetrics(redis_url or settings.REDIS_URL))
    return generate_latest(registry)
