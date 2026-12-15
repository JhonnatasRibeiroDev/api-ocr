"""F1 service tests use a disposable Postgres and a fully mocked portal."""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from testcontainers.postgres import PostgresContainer

from app.core.config import settings
from app.models import Document, GazetteIssue
from app.models.source import CollectionRun, Source
from app.modules.collector.bronze import LocalBlobStore
from app.modules.collector.portal import Edition, PortalFile, PortalParseError
from app.services.collector import CollectorExecutionError, CollectorService

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("ARGOS_DOCKER_TESTS") != "1",
        reason="Defina ARGOS_DOCKER_TESTS=1 para usar Postgres descartável",
    ),
]


@pytest.fixture(scope="module")
def service_sessions():
    with PostgresContainer("pgvector/pgvector:pg16", driver="psycopg") as postgres:
        url = postgres.get_connection_url()
        environment = {**os.environ, "DATABASE_URL": url}
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            env=environment,
            check=True,
            capture_output=True,
            text=True,
        )
        subprocess.run(
            [sys.executable, "-m", "alembic", "check"],
            env=environment,
            check=True,
            capture_output=True,
            text=True,
        )
        engine = create_engine(url)
        yield sessionmaker(engine, expire_on_commit=False)
        engine.dispose()


class MockPortal:
    def __init__(self, editions: list[Edition], downloads: dict[str, bytes] | None = None):
        self.editions = editions
        self.downloads = downloads or {}
        self.download_error: Exception | None = None
        self.total_override: int | None = None
        self.page_starts: list[tuple[int, int]] = []
        self.list_all_calls = 0
        self.downloads_requested: list[str] = []

    def __enter__(self) -> MockPortal:
        return self

    def __exit__(self, *_args) -> None:
        return None

    @property
    def total_editions(self) -> int:
        return self.total_override if self.total_override is not None else len(self.editions)

    def list_block(self, *, start: int, page_size: int) -> list[Edition]:
        self.page_starts.append((start, page_size))
        return list(self.editions[start - 1 : start - 1 + page_size])

    def open_session(self) -> list[Edition]:
        return list(self.editions)

    def list_all(self, *, page_size: int, total: int | None = None) -> list[Edition]:
        assert page_size == 500
        self.list_all_calls += 1
        return list(self.editions)

    def download(self, portal_hash: str, *, max_bytes: int) -> bytes:
        self.downloads_requested.append(portal_hash)
        if self.download_error:
            raise self.download_error
        data = self.downloads[portal_hash]
        assert len(data) <= max_bytes
        return data


def _minimal_pdf(page_count: int = 1) -> bytes:
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids ["
        + b" ".join(f"{idx} 0 R".encode() for idx in range(3, page_count + 3))
        + f"] /Count {page_count} >>".encode(),
    ]
    objects.extend(
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>" for _ in range(page_count)
    )
    parts = [b"%PDF-1.4\n"]
    offsets = [0]
    for object_id, body in enumerate(objects, 1):
        offsets.append(sum(map(len, parts)))
        parts.append(f"{object_id} 0 obj\n".encode() + body + b"\nendobj\n")
    xref_offset = sum(map(len, parts))
    parts.append(f"xref\n0 {len(offsets)}\n".encode())
    parts.append(b"0000000000 65535 f \n")
    parts.extend(f"{offset:010d} 00000 n \n".encode() for offset in offsets[1:])
    parts.append(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\n".encode())
    parts.append(f"startxref\n{xref_offset}\n%%EOF\n".encode())
    return b"".join(parts)


def _service(service_sessions, tmp_path: Path, portal: MockPortal) -> CollectorService:
    return CollectorService(
        service_sessions,
        blob_store=LocalBlobStore(tmp_path),
        portal_factory=lambda **_kwargs: portal,
        user_agent=settings.PORTAL_USER_AGENT,
    )


def _source_id(service_sessions) -> UUID:
    with service_sessions() as session:
        source = session.scalar(select(Source).where(Source.code == "alepi"))
        assert source is not None
        return source.id


def _finish_backfill_census(
    service, service_sessions, run_id, page_size, *, revalidate_no_file=False
):
    """Run persisted signature checks without dispatching pending fetches."""
    for _ in range(100):
        with service_sessions() as session:
            run = session.get(CollectionRun, run_id)
            assert run is not None
            if run.checkpoint.get("scan_done"):
                return
        service.backfill_source(
            "alepi",
            run_id=run_id,
            page_size=page_size,
            revalidate_no_file=revalidate_no_file,
        )
    raise AssertionError("backfill census did not finish")


def test_discover_is_idempotent_tracks_duplicates_and_no_file(service_sessions, tmp_path):
    portal_file = PortalFile("Diario 920.pdf", "a" * 32)
    portal = MockPortal(
        [
            Edition("920", date(2026, 12, 1), (portal_file,)),
            Edition("920", date(2026, 12, 1), ()),
        ]
    )
    service = _service(service_sessions, tmp_path, portal)

    first = service.discover_source("alepi")
    second = service.discover_source("alepi")

    assert first.status == second.status == "partial"
    assert first.discovered_count == 2
    assert first.no_file_count == 1
    assert len(first.fetch_requests) == len(second.fetch_requests) == 1
    assert first.fetch_requests[0].file_role == "main"

    with service_sessions() as session:
        issues = list(
            session.scalars(
                select(GazetteIssue)
                .where(GazetteIssue.number == 920)
                .order_by(GazetteIssue.dup_seq)
            )
        )
        runs = list(
            session.scalars(
                select(CollectionRun).where(CollectionRun.id.in_([first.run_id, second.run_id]))
            )
        )
        assert [(issue.dup_seq, issue.status, issue.file_count) for issue in issues] == [
            (0, "discovered", 1),
            (1, "no_file", 0),
        ]
        assert len(runs) == 2
        assert all(run.status == "partial" for run in runs)


def test_discovery_revalidates_no_file_when_pdf_appears(service_sessions, tmp_path):
    portal = MockPortal([Edition("921", date(2026, 12, 2), ())])
    service = _service(service_sessions, tmp_path, portal)

    first = service.discover_source("alepi")
    portal.editions = [Edition("921", date(2026, 12, 2), (PortalFile("921.pdf", "b" * 32),))]
    second = service.discover_source("alepi")

    assert first.no_file_count == 1
    assert second.no_file_count == 0
    assert len(second.fetch_requests) == 1
    with service_sessions() as session:
        issue = session.scalar(select(GazetteIssue).where(GazetteIssue.number == 921))
        assert issue is not None
        assert issue.status == "discovered"
        assert issue.no_file_since is None


def test_fetch_is_idempotent_and_versions_changed_content(service_sessions, tmp_path):
    first_hash = "c" * 32
    second_hash = "d" * 32
    first_pdf = _minimal_pdf(1)
    second_pdf = _minimal_pdf(2)
    portal = MockPortal(
        [Edition("922", date(2026, 12, 3), (PortalFile("922.pdf", first_hash),))],
        {first_hash: first_pdf, second_hash: second_pdf},
    )
    service = _service(service_sessions, tmp_path, portal)
    discovery = service.discover_source("alepi")
    issue_id = discovery.fetch_requests[0].issue_id
    stable_file_key = discovery.fetch_requests[0].file_key

    first = service.fetch_document(
        issue_id,
        first_hash,
        original_filename="922.pdf",
        file_key=stable_file_key,
    )
    repeated = service.fetch_document(
        issue_id,
        first_hash,
        original_filename="922.pdf",
        file_key=stable_file_key,
    )
    portal.editions = [Edition("922", date(2026, 12, 3), (PortalFile("922.pdf", second_hash),))]
    changed_discovery = service.discover_source("alepi")
    assert changed_discovery.fetch_requests[0].file_key == stable_file_key
    replacement = service.fetch_document(
        issue_id,
        second_hash,
        original_filename="922.pdf",
        file_key=changed_discovery.fetch_requests[0].file_key,
    )

    assert first.status == "succeeded"
    assert repeated.status == "skipped"
    assert replacement.status == "succeeded"
    assert first.sha256 != replacement.sha256
    with service_sessions() as session:
        versions = list(
            session.scalars(
                select(Document)
                .where(Document.gazette_issue_id == issue_id)
                .order_by(Document.created_at, Document.sha256)
            )
        )
        assert len(versions) == 2
        old = next(document for document in versions if document.id == first.document_id)
        current = next(document for document in versions if document.id == replacement.document_id)
        issue = session.get(GazetteIssue, issue_id)
        assert not old.is_current
        assert current.is_current
        assert current.supersedes_document_id == old.id
        assert issue is not None and issue.status == "fetched"


def test_failure_run_stores_only_sanitized_error(service_sessions, tmp_path):
    portal_hash = "e" * 32
    portal = MockPortal([Edition("923", date(2026, 12, 4), (PortalFile("923.pdf", portal_hash),))])
    portal.download_error = PortalParseError("secret cookie=not-for-db")
    service = _service(service_sessions, tmp_path, portal)
    discovery = service.discover_source("alepi")
    manually_discovered_issue_id = discovery.fetch_requests[0].issue_id

    with pytest.raises(CollectorExecutionError, match="PortalParseError") as error:
        service.fetch_document(manually_discovered_issue_id, portal_hash)
    assert "secret" not in str(error.value)

    with service_sessions() as session:
        run = session.scalar(
            select(CollectionRun)
            .where(CollectionRun.run_type == "fetch")
            .order_by(CollectionRun.started_at.desc())
        )
        failed_issue = session.get(GazetteIssue, manually_discovered_issue_id)
        assert run is not None
        assert run.status == "failed"
        assert run.error_summary == "Falha em fetch (PortalParseError)"
        assert "secret" not in run.error_summary
        assert failed_issue is not None and failed_issue.status == "failed"


def test_collection_tasks_are_disabled_and_beat_is_empty_by_default():
    from app.workers.celery_app import build_beat_schedule, celery_app
    from app.workers.collector import backfill_source, discover_source, revalidate_no_file

    assert settings.COLLECTOR_ENABLED is False
    assert settings.COLLECTOR_SCHEDULE_ENABLED is False
    assert settings.COLLECTOR_BACKFILL_ENABLED is False
    assert settings.COLLECTOR_RECONCILE_ENABLED is False
    assert settings.COLLECTOR_REVALIDATE_ENABLED is False
    assert celery_app.conf.beat_schedule == {}
    assert build_beat_schedule(False, True) == {}
    assert build_beat_schedule(True, False) == {}
    assert len(build_beat_schedule(True, True)) == 3
    assert discover_source.run("alepi")["status"] == "disabled"
    assert backfill_source.run("alepi")["status"] == "disabled"
    assert revalidate_no_file.run("alepi")["status"] == "disabled"
    assert len(build_beat_schedule(True, True, backfill_enabled=True, revalidate_enabled=True)) == 5


def test_failed_enqueue_remains_recoverable(service_sessions, tmp_path):
    portal_hash = "f" * 32
    pdf = _minimal_pdf()
    portal = MockPortal(
        [Edition("924", date(2026, 12, 5), (PortalFile("924.pdf", portal_hash),))],
        {portal_hash: pdf},
    )
    service = _service(service_sessions, tmp_path, portal)

    def fail_enqueue(_request):
        raise RuntimeError("broker unavailable")

    first = service.discover_source("alepi", enqueue_fetch=fail_enqueue)
    assert first.status == "partial"
    accepted = []
    assert service.recover_pending_fetches(accepted.append) >= 1
    request = next(item for item in accepted if item.portal_file_hash == portal_hash)
    assert service.recover_pending_fetches(accepted.append) == 0

    with service_sessions.begin() as session:
        run = session.get(CollectionRun, first.run_id)
        assert run is not None and run.status == "partial"
        assert run.checkpoint["queued_fetch_keys"]
        state = run.checkpoint["fetch_states"][request.checkpoint_key]
        assert state["status"] == "queued"
        checkpoint = dict(run.checkpoint)
        states = dict(checkpoint["fetch_states"])
        stale_state = dict(states[request.checkpoint_key])
        stale_state["queued_at"] = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat()
        states[request.checkpoint_key] = stale_state
        checkpoint["fetch_states"] = states
        run.checkpoint = checkpoint

    lost_queue_retry = []
    assert service.recover_pending_fetches(lost_queue_retry.append) == 1
    assert lost_queue_retry[0].checkpoint_key == request.checkpoint_key
    outcome = service.fetch_document(
        request.issue_id,
        request.portal_file_hash,
        original_filename=request.original_filename,
        file_key=request.file_key,
        file_role=request.file_role,
        file_ordinal=request.file_ordinal,
        parent_run_id=request.collection_run_id,
        parent_request_key=request.checkpoint_key,
    )
    duplicate = service.fetch_document(
        request.issue_id,
        request.portal_file_hash,
        original_filename=request.original_filename,
        file_key=request.file_key,
        file_role=request.file_role,
        file_ordinal=request.file_ordinal,
        parent_run_id=request.collection_run_id,
        parent_request_key=request.checkpoint_key,
    )
    assert outcome.status == "succeeded" and duplicate.status == "skipped"
    assert portal.downloads_requested == [portal_hash]
    with service_sessions() as session:
        run = session.get(CollectionRun, first.run_id)
        assert run is not None and run.status == "succeeded"
        assert run.checkpoint["fetch_states"][request.checkpoint_key]["status"] == "complete"


def test_ambiguous_filename_is_reported_without_fetch_request(service_sessions, tmp_path):
    first_hash = "1" * 32
    new_hash = "2" * 32
    pdf = _minimal_pdf()
    portal = MockPortal(
        [Edition("925", date(2026, 12, 6), (PortalFile("925.pdf", first_hash),))],
        {first_hash: pdf},
    )
    service = _service(service_sessions, tmp_path, portal)
    initial = service.discover_source("alepi")
    issue_id = initial.fetch_requests[0].issue_id
    service.fetch_document(issue_id, first_hash, original_filename="925.pdf")
    with service_sessions.begin() as session:
        session.add(
            Document(
                gazette_issue_id=issue_id,
                file_key="manual-second-current",
                portal_file_hash="3" * 32,
                sha256="4" * 64,
                storage_uri="bronze://test/other.pdf",
                original_filename="925.pdf",
                file_role="main",
                file_ordinal=2,
                media_type="application/pdf",
                bytes=len(pdf),
                page_count=1,
                fetched_at=datetime.now(timezone.utc),
                status="verified",
                source_url_status="unavailable",
                is_current=True,
            )
        )
    portal.editions = [Edition("925", date(2026, 12, 6), (PortalFile("925.pdf", new_hash),))]

    outcome = service.discover_source("alepi")

    assert outcome.status == "partial"
    assert outcome.fetch_requests == ()
    assert outcome.ambiguous_files and "multiple_current_documents" in outcome.ambiguous_files[0]


def test_historical_backfill_checkpoints_resumes_at_nonoverlapping_last_page(
    service_sessions, tmp_path
):
    repeated_date = date(2026, 12, 10)
    first_pdf = _minimal_pdf(1)
    second_pdf = _minimal_pdf(2)
    portal = MockPortal(
        [
            Edition("930", repeated_date, (PortalFile("930.pdf", "a" * 32),)),
            Edition("929", date(2026, 12, 9)),
            Edition("930", repeated_date, (PortalFile("930-retificado.pdf", "b" * 32),)),
        ],
        {"a" * 32: first_pdf, "b" * 32: second_pdf},
    )
    service = _service(service_sessions, tmp_path, portal)
    accepted = []

    first = service.backfill_source(
        "alepi", page_size=2, batch_size=1, enqueue_fetch=accepted.append
    )
    assert first.status == "partial" and first.has_more
    assert first.scanned_count == 2
    assert first.queued_fetches == 0
    assert accepted == []

    resumed = service.backfill_source(
        "alepi",
        run_id=first.run_id,
        page_size=2,
        batch_size=1,
        enqueue_fetch=accepted.append,
    )

    assert resumed.status == "partial" and resumed.has_more
    assert resumed.scanned_count == 3
    assert resumed.no_file_count == 1
    assert resumed.queued_fetches == 0
    _finish_backfill_census(service, service_sessions, first.run_id, 2)
    assert [start for start, _ in portal.page_starts] == [1, 3, 1, 3, 1, 3]

    queued_first = service.backfill_source(
        "alepi", run_id=first.run_id, page_size=2, batch_size=1, enqueue_fetch=accepted.append
    )
    assert queued_first.queued_fetches == 1 and queued_first.has_more
    queued_second = service.backfill_source(
        "alepi", run_id=first.run_id, page_size=2, batch_size=1, enqueue_fetch=accepted.append
    )
    assert queued_second.queued_fetches == 1

    finished = service.backfill_source(
        "alepi",
        run_id=first.run_id,
        page_size=2,
        batch_size=1,
        enqueue_fetch=accepted.append,
    )
    assert finished.status == "partial" and not finished.has_more
    assert finished.scanned_count == 3
    assert [request.portal_file_hash for request in accepted] == ["a" * 32, "b" * 32]
    for request in accepted:
        service.fetch_document(
            request.issue_id,
            request.portal_file_hash,
            original_filename=request.original_filename,
            file_key=request.file_key,
            file_role=request.file_role,
            file_ordinal=request.file_ordinal,
            parent_run_id=request.collection_run_id,
            parent_request_key=request.checkpoint_key,
        )
    with service_sessions() as session:
        repeated = list(
            session.scalars(
                select(GazetteIssue)
                .where(GazetteIssue.number == 930)
                .order_by(GazetteIssue.dup_seq)
            )
        )
        no_file = session.scalar(select(GazetteIssue).where(GazetteIssue.number == 929))
        assert [issue.dup_seq for issue in repeated] == [0, 1]
        assert no_file is not None and no_file.status == "no_file"
        run = session.get(CollectionRun, first.run_id)
        assert run is not None and run.status == "succeeded"
    with service_sessions.begin() as session:
        run = session.get(CollectionRun, first.run_id)
        assert run is not None
        run.status = "failed"


def test_historical_backfill_does_not_advance_on_wrong_last_page_count(service_sessions, tmp_path):
    portal = MockPortal(
        [
            Edition("931", date(2026, 12, 11)),
            Edition("932", date(2026, 12, 12)),
            Edition("933", date(2026, 12, 13)),
        ]
    )
    portal.total_override = 4
    service = _service(service_sessions, tmp_path, portal)

    first = service.backfill_source("alepi", page_size=2, enqueue_fetch=lambda _req: None)
    assert first.has_more and first.scanned_count == 2
    second = service.backfill_source(
        "alepi", run_id=first.run_id, page_size=2, enqueue_fetch=lambda _req: None
    )

    assert second.status == "partial"
    assert second.error and "esperado 2, recebido 1" in second.error
    with service_sessions.begin() as session:
        run = session.get(CollectionRun, first.run_id)
        assert run is not None
        assert run.checkpoint["next_start"] == 3
        assert run.checkpoint["total_editions"] == 4
        run.status = "failed"


def test_same_total_page_shift_is_detected_before_fetch_dispatch(service_sessions, tmp_path):
    portal = MockPortal(
        [
            Edition("941", date(2025, 1, 1)),
            Edition("942", date(2025, 1, 2)),
            Edition("943", date(2025, 1, 3)),
            Edition("944", date(2025, 1, 4)),
        ]
    )
    service = _service(service_sessions, tmp_path, portal)
    first = service.backfill_source("alepi", page_size=2)
    portal.editions = [
        Edition("940", date(2024, 12, 31)),
        Edition("941", date(2025, 1, 1)),
        Edition("943", date(2025, 1, 3)),
        Edition("944", date(2025, 1, 4)),
    ]

    second = service.backfill_source("alepi", run_id=first.run_id, page_size=2)
    validation = service.backfill_source("alepi", run_id=first.run_id, page_size=2)

    assert second.scanned_count == 4 and second.has_more
    assert validation.status == "partial" and validation.error
    assert "divergiu" in validation.error
    assert validation.has_more is False
    with service_sessions() as session:
        run = session.get(CollectionRun, first.run_id)
        assert run is not None
        assert run.checkpoint["scan_done"] is False
        assert run.checkpoint["next_start"] == 5
        assert "3" in run.checkpoint["page_signatures"]
        issue_numbers = set(
            session.scalars(select(GazetteIssue.number).where(GazetteIssue.number >= 940))
        )
        assert issue_numbers.isdisjoint({940, 941, 942, 943, 944})
    with service_sessions.begin() as session:
        run = session.get(CollectionRun, first.run_id)
        assert run is not None
        run.status = "failed"


def test_inverted_duplicate_rows_do_not_remap_dup_seq_during_validation(service_sessions, tmp_path):
    repeated_date = date(2025, 2, 2)
    file_a = PortalFile("official-a.pdf", "a" * 32)
    file_b = PortalFile("official-b.pdf", "b" * 32)
    portal = MockPortal(
        [
            Edition("945", repeated_date, (file_a,)),
            Edition("946", date(2025, 2, 3)),
            Edition("945", repeated_date, (file_b,)),
        ]
    )
    service = _service(service_sessions, tmp_path, portal)
    first = service.backfill_source("alepi", page_size=2)
    portal.editions = [
        Edition("945", repeated_date, (file_b,)),
        Edition("946", date(2025, 2, 3)),
        Edition("945", repeated_date, (file_a,)),
    ]
    service.backfill_source("alepi", run_id=first.run_id, page_size=2)
    validation = service.backfill_source("alepi", run_id=first.run_id, page_size=2)

    assert validation.status == "partial" and validation.error and "divergiu" in validation.error
    with service_sessions() as session:
        issues = list(
            session.scalars(
                select(GazetteIssue)
                .where(GazetteIssue.number == 945)
                .order_by(GazetteIssue.dup_seq)
            )
        )
        run = session.get(CollectionRun, first.run_id)
        assert issues == []
        assert run is not None and run.checkpoint["scan_done"] is False
        assert run.checkpoint["fetch_requests"] == []
    with service_sessions.begin() as session:
        run = session.get(CollectionRun, first.run_id)
        assert run is not None
        run.status = "failed"


def test_inverted_existing_duplicate_file_mapping_is_marked_for_review(service_sessions, tmp_path):
    repeated_date = date(2025, 2, 4)
    file_a = PortalFile("official-a.pdf", "e" * 32)
    file_b = PortalFile("official-b.pdf", "f" * 32)
    portal = MockPortal(
        [Edition("948", repeated_date, (file_a,)), Edition("948", repeated_date, (file_b,))],
        {"e" * 32: _minimal_pdf(), "f" * 32: _minimal_pdf(2)},
    )
    service = _service(service_sessions, tmp_path, portal)
    discovery = service.discover_source("alepi")
    for request in discovery.fetch_requests:
        service.fetch_document(
            request.issue_id,
            request.portal_file_hash,
            original_filename=request.original_filename,
            file_key=request.file_key,
        )
    with service_sessions() as session:
        before = list(
            session.execute(
                select(GazetteIssue.dup_seq, Document.portal_file_hash)
                .join(Document, Document.gazette_issue_id == GazetteIssue.id)
                .where(GazetteIssue.number == 948, Document.is_current.is_(True))
                .order_by(GazetteIssue.dup_seq)
            )
        )
    portal.editions.reverse()

    run = service.backfill_source("alepi", page_size=500)
    _finish_backfill_census(service, service_sessions, run.run_id, 500)

    with service_sessions() as session:
        after = list(
            session.execute(
                select(GazetteIssue.dup_seq, Document.portal_file_hash)
                .join(Document, Document.gazette_issue_id == GazetteIssue.id)
                .where(GazetteIssue.number == 948, Document.is_current.is_(True))
                .order_by(GazetteIssue.dup_seq)
            )
        )
        row = session.get(CollectionRun, run.run_id)
        assert row is not None
        assert row.checkpoint["scan_done"] is True
        assert any(
            "duplicate_rows_require_review" in marker
            for marker in row.checkpoint["ambiguous_files"]
        )
        assert row.status == "partial"
    assert after == before
    with service_sessions.begin() as session:
        row = session.get(CollectionRun, run.run_id)
        assert row is not None
        row.status = "failed"


def test_future_retry_remains_scheduled_and_filename_rename_requires_review(
    service_sessions, tmp_path
):
    original_hash = "c" * 32
    replacement_hash = "d" * 32
    portal = MockPortal(
        [Edition("947", date(2025, 3, 3), (PortalFile("old-name.pdf", original_hash),))],
        {original_hash: _minimal_pdf(), replacement_hash: _minimal_pdf(2)},
    )
    service = _service(service_sessions, tmp_path, portal)
    run = service.backfill_source("alepi", page_size=2)
    _finish_backfill_census(service, service_sessions, run.run_id, 2)
    with service_sessions.begin() as session:
        row = session.get(CollectionRun, run.run_id)
        assert row is not None
        checkpoint = dict(row.checkpoint)
        key = next(iter(row.checkpoint["fetch_states"]))
        states = dict(checkpoint["fetch_states"])
        states[key] = {
            "status": "pending",
            "retry_at": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
        }
        checkpoint["fetch_states"] = states
        row.checkpoint = checkpoint
    accepted = []
    retry = service.backfill_source(
        "alepi", run_id=run.run_id, page_size=2, enqueue_fetch=accepted.append
    )
    assert retry.has_more and retry.queued_fetches == 0 and accepted == []
    with service_sessions.begin() as session:
        row = session.get(CollectionRun, run.run_id)
        assert row is not None
        row.status = "failed"

    discovery = service.discover_source("alepi")
    issue_id = discovery.fetch_requests[0].issue_id
    service.fetch_document(issue_id, original_hash, original_filename="old-name.pdf")
    portal.editions = [
        Edition("947", date(2025, 3, 3), (PortalFile("renamed-file.pdf", replacement_hash),))
    ]
    renamed = service.discover_source("alepi")
    assert renamed.fetch_requests == ()
    assert renamed.ambiguous_files
    assert "unmatched_filename_requires_review" in renamed.ambiguous_files[0]


def test_changed_portal_total_preserves_cursor_and_resumes_when_consistent(
    service_sessions, tmp_path
):
    portal = MockPortal(
        [
            Edition("935", date(2026, 12, 11)),
            Edition("936", date(2026, 12, 12)),
            Edition("937", date(2026, 12, 13)),
        ]
    )
    service = _service(service_sessions, tmp_path, portal)
    first = service.backfill_source("alepi", page_size=2, enqueue_fetch=lambda _req: None)
    portal.total_override = 4
    changed = service.backfill_source(
        "alepi", run_id=first.run_id, page_size=2, enqueue_fetch=lambda _req: None
    )
    assert changed.status == "partial" and changed.error
    with service_sessions() as session:
        run = session.get(CollectionRun, first.run_id)
        assert run is not None
        assert run.checkpoint["next_start"] == 3
        assert run.checkpoint["total_editions"] == 3

    portal.total_override = None
    resumed = service.backfill_source(
        "alepi", run_id=first.run_id, page_size=2, enqueue_fetch=lambda _req: None
    )
    assert resumed.status == "partial" and resumed.has_more
    assert resumed.scanned_count == 3
    _finish_backfill_census(service, service_sessions, first.run_id, 2)
    finished = service.backfill_source(
        "alepi", run_id=first.run_id, page_size=2, enqueue_fetch=lambda _req: None
    )
    assert finished.status == "succeeded"
    assert [start for start, _ in portal.page_starts] == [1, 3, 1, 3, 1, 3]


def test_no_file_revalidation_tracks_persistent_absence_and_file_appearance(
    service_sessions, tmp_path
):
    portal = MockPortal([Edition("934", date(2026, 12, 14))])
    service = _service(service_sessions, tmp_path, portal)
    service.discover_source("alepi")
    issue_id = None
    with service_sessions() as session:
        issue = session.scalar(select(GazetteIssue).where(GazetteIssue.number == 934))
        assert issue is not None
        issue_id = issue.id

    service.backfill_source(
        "alepi",
        page_size=500,
        enqueue_fetch=lambda _req: None,
        revalidate_no_file=True,
    )
    with service_sessions() as session:
        first_run = session.scalar(
            select(CollectionRun)
            .where(CollectionRun.run_type == "revalidate")
            .order_by(CollectionRun.started_at.desc())
        )
        assert first_run is not None
        first_run_id = first_run.id
    _finish_backfill_census(service, service_sessions, first_run_id, 500, revalidate_no_file=True)
    service.backfill_source(
        "alepi",
        run_id=first_run_id,
        page_size=500,
        enqueue_fetch=lambda _req: None,
        revalidate_no_file=True,
    )
    with service_sessions() as session:
        issue = session.get(GazetteIssue, issue_id)
        assert issue is not None
        assert issue.last_revalidated_at is not None
        assert issue.revalidation_count == 1

    portal.editions = [Edition("934", date(2026, 12, 14), (PortalFile("934.pdf", "c" * 32),))]
    portal.downloads["c" * 32] = _minimal_pdf()
    accepted = []
    appeared = service.backfill_source(
        "alepi",
        page_size=500,
        enqueue_fetch=accepted.append,
        revalidate_no_file=True,
    )
    assert appeared.status == "partial"
    _finish_backfill_census(
        service, service_sessions, appeared.run_id, 500, revalidate_no_file=True
    )
    appeared = service.backfill_source(
        "alepi",
        run_id=appeared.run_id,
        page_size=500,
        enqueue_fetch=accepted.append,
        revalidate_no_file=True,
    )
    assert len(accepted) == 1 and accepted[0].issue_id == issue_id
    service.fetch_document(
        accepted[0].issue_id,
        accepted[0].portal_file_hash,
        original_filename=accepted[0].original_filename,
        file_key=accepted[0].file_key,
        file_role=accepted[0].file_role,
        file_ordinal=accepted[0].file_ordinal,
        parent_run_id=accepted[0].collection_run_id,
        parent_request_key=accepted[0].checkpoint_key,
    )
    with service_sessions() as session:
        issue = session.get(GazetteIssue, issue_id)
        assert issue is not None and issue.status == "fetched"


def test_fetch_verifies_historical_issue_beyond_initial_window(service_sessions, tmp_path):
    target_hash = "9" * 32
    target = Edition("199", date(2014, 1, 2), (PortalFile("historical.pdf", target_hash),))
    portal = MockPortal(
        [Edition(str(i + 1), date(2026, 1, (i % 28) + 1)) for i in range(140)] + [target],
        {target_hash: _minimal_pdf()},
    )
    original_open = portal.open_session
    portal.open_session = lambda: original_open()[:140]  # first-window-only session response
    service = _service(service_sessions, tmp_path, portal)
    source_id = _source_id(service_sessions)
    with service_sessions.begin() as session:
        issue = GazetteIssue(
            source_id=source_id,
            edition_key="alepi:2014:199:2014-01-02:0",
            year=2014,
            number=199,
            publication_date=date(2014, 1, 2),
            dup_seq=0,
            issue_type="ordinary",
            status="discovered",
            file_count=1,
        )
        session.add(issue)
        session.flush()
        issue_id = issue.id

    outcome = service.fetch_document(
        issue_id,
        target_hash,
        original_filename="historical.pdf",
    )

    assert outcome.status == "succeeded"
    assert portal.list_all_calls == 1
