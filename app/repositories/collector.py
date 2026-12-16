from __future__ import annotations

from datetime import date, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import case, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Document, GazetteIssue
from app.models.source import CollectionRun, Source


def get_source(session: Session, source_ref: UUID | str) -> Source | None:
    if isinstance(source_ref, UUID):
        return session.get(Source, source_ref)
    try:
        source_id = UUID(source_ref)
    except (ValueError, TypeError):
        return session.scalar(select(Source).where(Source.code == source_ref))
    return session.get(Source, source_id)


def create_run(session: Session, source_id: UUID, run_type: str, now: datetime) -> CollectionRun:
    run = CollectionRun(
        id=uuid4(),
        source_id=source_id,
        run_type=run_type,
        status="running",
        started_at=now,
        metrics={},
        checkpoint={},
    )
    session.add(run)
    session.flush()
    return run


def finish_run(
    session: Session,
    run_id: UUID,
    *,
    status: str,
    now: datetime,
    discovered_count: int = 0,
    no_file_count: int = 0,
    fetched_count: int = 0,
    error_count: int = 0,
    error_summary: str | None = None,
    metrics: dict[str, Any] | None = None,
    checkpoint: dict[str, Any] | None = None,
) -> CollectionRun:
    run = session.get(CollectionRun, run_id)
    if run is None:
        raise LookupError("collection run not found")
    run.status = status
    run.finished_at = now
    run.discovered_count = discovered_count
    run.no_file_count = no_file_count
    run.fetched_count = fetched_count
    run.error_count = error_count
    run.error_summary = error_summary
    run.metrics = metrics or {}
    if checkpoint is not None:
        run.checkpoint = checkpoint
    return run


def upsert_issue(
    session: Session,
    *,
    source_id: UUID,
    edition_key: str,
    year: int,
    number: int,
    publication_date: date,
    dup_seq: int,
    issue_type: str,
    file_count: int,
    now: datetime,
) -> GazetteIssue:
    initial_status = "discovered" if file_count else "no_file"
    stmt = insert(GazetteIssue).values(
        source_id=source_id,
        edition_key=edition_key,
        year=year,
        number=number,
        publication_date=publication_date,
        dup_seq=dup_seq,
        issue_type=issue_type,
        file_count=file_count,
        status=initial_status,
        no_file_since=None if file_count else now,
        discovered_at=now,
        last_seen_at=now,
    )
    stmt = stmt.on_conflict_do_update(
        constraint="uq_gazette_issues_identity",
        set_={
            "edition_key": stmt.excluded.edition_key,
            "issue_type": stmt.excluded.issue_type,
            "file_count": stmt.excluded.file_count,
            "last_seen_at": stmt.excluded.last_seen_at,
            "status": case(
                (GazetteIssue.status == "no_file", "discovered"),
                else_=GazetteIssue.status,
            )
            if file_count
            else case(
                (
                    GazetteIssue.status.in_(
                        ["published", "needs_review", "extracted", "segmented"]
                    ),
                    GazetteIssue.status,
                ),
                else_="no_file",
            ),
            "no_file_since": None if file_count else func.coalesce(GazetteIssue.no_file_since, now),
        },
    )
    session.execute(stmt)
    session.flush()
    issue = session.scalar(
        select(GazetteIssue).where(
            GazetteIssue.source_id == source_id,
            GazetteIssue.year == year,
            GazetteIssue.number == number,
            GazetteIssue.publication_date == publication_date,
            GazetteIssue.dup_seq == dup_seq,
        )
    )
    if issue is None:
        raise LookupError("gazette issue upsert failed")
    return issue


def get_issue_by_identity(
    session: Session,
    *,
    source_id: UUID,
    year: int,
    number: int,
    publication_date: date,
    dup_seq: int,
) -> GazetteIssue | None:
    return session.scalar(
        select(GazetteIssue).where(
            GazetteIssue.source_id == source_id,
            GazetteIssue.year == year,
            GazetteIssue.number == number,
            GazetteIssue.publication_date == publication_date,
            GazetteIssue.dup_seq == dup_seq,
        )
    )


def has_current_portal_file(session: Session, issue_id: UUID, portal_hash: str) -> bool:
    return (
        session.scalar(
            select(Document.id).where(
                Document.gazette_issue_id == issue_id,
                Document.portal_file_hash == portal_hash,
                Document.is_current.is_(True),
            )
        )
        is not None
    )


def current_file_keys_for_name(session: Session, issue_id: UUID, filename: str) -> list[str]:
    if not filename:
        return []
    matches = list(
        session.scalars(
            select(Document.file_key).where(
                Document.gazette_issue_id == issue_id,
                Document.is_current.is_(True),
                func.lower(Document.original_filename) == filename.lower(),
            )
        )
    )
    return matches


def has_current_documents(session: Session, issue_id: UUID) -> bool:
    return (
        session.scalar(
            select(Document.id).where(
                Document.gazette_issue_id == issue_id,
                Document.is_current.is_(True),
            )
        )
        is not None
    )


def current_document_identities(session: Session, issue_id: UUID) -> list[tuple[str, str]]:
    rows = session.execute(
        select(Document.portal_file_hash, Document.original_filename).where(
            Document.gazette_issue_id == issue_id,
            Document.is_current.is_(True),
        )
    )
    return sorted(
        ((portal_hash or "").lower(), (filename or "").casefold()) for portal_hash, filename in rows
    )


def get_issue_with_source(session: Session, issue_id: UUID) -> GazetteIssue | None:
    return session.scalar(select(GazetteIssue).where(GazetteIssue.id == issue_id).with_for_update())


def get_current_document(session: Session, issue_id: UUID, file_key: str) -> Document | None:
    return session.scalar(
        select(Document)
        .where(
            Document.gazette_issue_id == issue_id,
            Document.file_key == file_key,
            Document.is_current.is_(True),
        )
        .with_for_update()
    )


def get_document_by_sha(session: Session, issue_id: UUID, sha256: str) -> Document | None:
    return session.scalar(
        select(Document).where(
            Document.gazette_issue_id == issue_id,
            Document.sha256 == sha256,
        )
    )


def count_current_documents(session: Session, issue_id: UUID) -> int:
    from sqlalchemy import func

    return int(
        session.scalar(
            select(func.count(Document.id)).where(
                Document.gazette_issue_id == issue_id,
                Document.is_current.is_(True),
            )
        )
        or 0
    )
