from __future__ import annotations

import hashlib
from contextlib import contextmanager
from collections.abc import Iterator
from uuid import UUID

from app.core.config import settings
from app.core.database import SessionLocal
from app.modules.collector.request_coordinator import (
    RedisCoordinatorUnavailable,
    RedisPortalCoordinator,
)
from app.services.collector import CollectorService, FetchRequest
from app.workers.celery_app import celery_app

_JOB_LOCK_TTL_SECONDS = 900


@contextmanager
def _service() -> Iterator[CollectorService]:
    coordinator = RedisPortalCoordinator.from_url(settings.REDIS_URL)
    try:
        yield CollectorService(SessionLocal, request_coordinator=coordinator)
    finally:
        coordinator.close()


@contextmanager
def _job_lock(name: str) -> Iterator[bool]:
    coordinator = RedisPortalCoordinator.from_url(settings.REDIS_URL)
    try:
        token = coordinator.acquire_job_lock(name, ttl_seconds=_JOB_LOCK_TTL_SECONDS)
    except Exception:
        coordinator.close()
        raise
    try:
        yield token is not None
    finally:
        if token is not None:
            coordinator.release_job_lock(name, token)
        coordinator.close()


def _enqueue_fetch(request: FetchRequest) -> None:
    fetch_document.apply_async(
        args=[str(request.issue_id), request.portal_file_hash],
        kwargs={
            "original_filename": request.original_filename,
            "file_key": request.file_key,
            "file_role": request.file_role,
            "file_ordinal": request.file_ordinal,
            "parent_run_id": (
                str(request.collection_run_id) if request.collection_run_id else None
            ),
            "parent_request_key": request.checkpoint_key,
        },
        queue="collect",
    )


@celery_app.task(name="collector.discover_source")
def discover_source(source_ref: str = "alepi") -> dict[str, int | str | tuple[str, ...]]:
    if not settings.COLLECTOR_ENABLED:
        return {"status": "disabled", "discovered_count": 0, "no_file_count": 0}

    queue_count = 0

    def enqueue(request: FetchRequest) -> None:
        nonlocal queue_count
        _enqueue_fetch(request)
        queue_count += 1

    with _service() as service:
        service.recover_pending_fetches(enqueue)
        outcome = service.discover_source(source_ref, enqueue_fetch=enqueue)
    return {
        "status": outcome.status,
        "discovered_count": outcome.discovered_count,
        "no_file_count": outcome.no_file_count,
        "queued_fetches": queue_count,
        "ambiguous_files": outcome.ambiguous_files,
    }


@celery_app.task(name="collector.reconcile_source", bind=True, max_retries=3)
def reconcile_source(task, source_ref: str = "alepi") -> dict[str, int | str]:
    if not (settings.COLLECTOR_ENABLED and settings.COLLECTOR_RECONCILE_ENABLED):
        return {"status": "disabled", "discovered_count": 0, "no_file_count": 0}
    try:
        with _job_lock("reconcile") as acquired:
            if not acquired:
                return {"status": "skipped_locked", "discovered_count": 0, "no_file_count": 0}
            with _service() as service:
                service.recover_pending_fetches(_enqueue_fetch)
                outcome = service.discover_source(
                    source_ref,
                    enqueue_fetch=_enqueue_fetch,
                    run_type="reconcile",
                )
    except RedisCoordinatorUnavailable as exc:
        retry_count = int(task.request.retries)
        delay = min(30 * (2**retry_count), 120)
        raise task.retry(exc=exc, countdown=delay, max_retries=3) from None
    return {
        "status": outcome.status,
        "discovered_count": outcome.discovered_count,
        "no_file_count": outcome.no_file_count,
    }


@celery_app.task(name="collector.backfill_source", bind=True, max_retries=3)
def backfill_source(
    task, source_ref: str = "alepi", run_id: str | None = None
) -> dict[str, int | str | bool]:
    if not (settings.COLLECTOR_ENABLED and settings.COLLECTOR_BACKFILL_ENABLED):
        return {"status": "disabled", "scanned_count": 0, "queued_fetches": 0, "has_more": False}
    try:
        lock_context = _job_lock("historical")
        with lock_context as acquired:
            if not acquired:
                continuation_queued = False
                try:
                    backfill_source.apply_async(
                        args=[source_ref, run_id],
                        queue="collect",
                        countdown=_JOB_LOCK_TTL_SECONDS,
                    )
                    continuation_queued = True
                except Exception:
                    pass
                return {
                    "status": "skipped_locked",
                    "scanned_count": 0,
                    "queued_fetches": 0,
                    "has_more": True,
                    "continuation_queued": continuation_queued,
                }
            with _service() as service:
                outcome = service.backfill_source(
                    source_ref,
                    run_id=run_id,
                    page_size=settings.COLLECTOR_BACKFILL_PAGE_SIZE,
                    batch_size=settings.COLLECTOR_BACKFILL_BATCH_SIZE,
                    enqueue_fetch=_enqueue_fetch,
                )
    except RedisCoordinatorUnavailable as exc:
        retry_count = int(task.request.retries)
        delay = min(30 * (2**retry_count), 120)
        raise task.retry(exc=exc, countdown=delay, max_retries=3) from None
    continuation_queued = False
    if outcome.has_more or outcome.inflight_fetches:
        try:
            backfill_source.apply_async(
                args=[source_ref, str(outcome.run_id)],
                queue="collect",
                countdown=60 if outcome.has_more else 900,
            )
            continuation_queued = True
        except Exception:
            # The next scheduled/manual invocation resumes from the DB cursor.
            pass
    return {
        "status": outcome.status,
        "run_id": str(outcome.run_id),
        "scanned_count": outcome.scanned_count,
        "no_file_count": outcome.no_file_count,
        "queued_fetches": outcome.queued_fetches,
        "has_more": outcome.has_more,
        "inflight_fetches": outcome.inflight_fetches,
        "continuation_queued": continuation_queued,
    }


@celery_app.task(name="collector.revalidate_no_file", bind=True, max_retries=3)
def revalidate_no_file(
    task,
    source_ref: str = "alepi",
    run_id: str | None = None,
) -> dict[str, int | str | bool]:
    if not (settings.COLLECTOR_ENABLED and settings.COLLECTOR_REVALIDATE_ENABLED):
        return {"status": "disabled", "scanned_count": 0, "queued_fetches": 0, "has_more": False}
    try:
        with _job_lock("historical") as acquired:
            if not acquired:
                continuation_queued = False
                try:
                    revalidate_no_file.apply_async(
                        args=[source_ref, run_id],
                        queue="collect",
                        countdown=_JOB_LOCK_TTL_SECONDS,
                    )
                    continuation_queued = True
                except Exception:
                    pass
                return {
                    "status": "skipped_locked",
                    "scanned_count": 0,
                    "queued_fetches": 0,
                    "has_more": True,
                    "continuation_queued": continuation_queued,
                }
            with _service() as service:
                outcome = service.backfill_source(
                    source_ref,
                    run_id=run_id,
                    page_size=settings.COLLECTOR_BACKFILL_PAGE_SIZE,
                    batch_size=settings.COLLECTOR_BACKFILL_BATCH_SIZE,
                    enqueue_fetch=_enqueue_fetch,
                    revalidate_no_file=True,
                )
    except RedisCoordinatorUnavailable as exc:
        retry_count = int(task.request.retries)
        delay = min(30 * (2**retry_count), 120)
        raise task.retry(exc=exc, countdown=delay, max_retries=3) from None
    continuation_queued = False
    if outcome.has_more or outcome.inflight_fetches:
        try:
            revalidate_no_file.apply_async(
                args=[source_ref, str(outcome.run_id)],
                queue="collect",
                countdown=60 if outcome.has_more else 900,
            )
            continuation_queued = True
        except Exception:
            pass
    return {
        "status": outcome.status,
        "run_id": str(outcome.run_id),
        "scanned_count": outcome.scanned_count,
        "no_file_count": outcome.no_file_count,
        "queued_fetches": outcome.queued_fetches,
        "has_more": outcome.has_more,
        "inflight_fetches": outcome.inflight_fetches,
        "continuation_queued": continuation_queued,
    }


@celery_app.task(name="collector.fetch_document", bind=True, max_retries=3)
def fetch_document(
    task,
    issue_id: str | UUID,
    portal_file_hash: str,
    *,
    original_filename: str = "",
    file_key: str | None = None,
    file_role: str | None = None,
    file_ordinal: int = 1,
    parent_run_id: str | UUID | None = None,
    parent_request_key: str | None = None,
) -> dict[str, str | None]:
    if not settings.COLLECTOR_ENABLED:
        return {"status": "disabled", "document_id": None, "sha256": None}

    fetch_identity = f"{issue_id}:{file_key or portal_file_hash}:{portal_file_hash.lower()}"
    lock_suffix = hashlib.sha256(fetch_identity.encode()).hexdigest()
    try:
        with _job_lock(f"fetch-{lock_suffix}") as acquired:
            if not acquired:
                return {"status": "skipped_locked", "document_id": None, "sha256": None}
            with _service() as service:
                outcome = service.fetch_document(
                    issue_id,
                    portal_file_hash,
                    original_filename=original_filename,
                    file_key=file_key,
                    file_role=file_role,
                    file_ordinal=file_ordinal,
                    parent_run_id=parent_run_id,
                    parent_request_key=parent_request_key,
                )
    except RedisCoordinatorUnavailable as exc:
        retry_count = int(task.request.retries)
        delay = min(30 * (2**retry_count), 120)
        raise task.retry(exc=exc, countdown=delay, max_retries=3) from None
    return {
        "status": outcome.status,
        "document_id": str(outcome.document_id) if outcome.document_id else None,
        "sha256": outcome.sha256,
    }
