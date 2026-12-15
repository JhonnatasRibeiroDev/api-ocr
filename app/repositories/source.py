from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import case, func, select
from sqlalchemy.orm import aliased
from sqlalchemy.orm import Session

from app.models import Document, GazetteIssue
from app.models.source import CollectionRun, Source


@dataclass(frozen=True, slots=True)
class SourceStatusRecord:
    source: Source
    last_run_status: str | None
    last_attempt_at: datetime | None
    last_success_at: datetime | None
    issues_total: int | None
    issues_with_file: int | None
    issues_no_file: int | None
    latest_issue_date: date | None


class SourceRepository:
    def __init__(self, session: Session):
        self.session = session

    def list_sources(self, code: str | None) -> list[Source]:
        statement = select(Source).where(Source.is_active.is_(True)).order_by(Source.code)
        if code is not None:
            statement = statement.where(Source.code == code)
        return list(self.session.scalars(statement))

    def status_rows(self, code: str | None) -> list[SourceStatusRecord]:
        """Fetch source and coverage aggregates in one SQL statement."""
        latest = aliased(CollectionRun)
        successful = aliased(CollectionRun)
        latest_status = (
            select(latest.status)
            .where(latest.source_id == Source.id)
            .order_by(
                func.coalesce(latest.started_at, latest.created_at).desc(),
                latest.created_at.desc(),
                latest.id.desc(),
            )
            .limit(1)
            .scalar_subquery()
        )
        latest_attempt = (
            select(func.coalesce(latest.started_at, latest.created_at))
            .where(latest.source_id == Source.id)
            .order_by(
                func.coalesce(latest.started_at, latest.created_at).desc(),
                latest.created_at.desc(),
                latest.id.desc(),
            )
            .limit(1)
            .scalar_subquery()
        )
        latest_success = (
            select(
                func.coalesce(
                    successful.finished_at,
                    successful.started_at,
                    successful.created_at,
                )
            )
            .where(
                successful.source_id == Source.id,
                successful.status == "succeeded",
            )
            .order_by(
                func.coalesce(
                    successful.finished_at,
                    successful.started_at,
                    successful.created_at,
                ).desc(),
                successful.created_at.desc(),
                successful.id.desc(),
            )
            .limit(1)
            .scalar_subquery()
        )
        issue_counts = (
            select(
                GazetteIssue.source_id.label("source_id"),
                func.count(GazetteIssue.id).label("issues_total"),
                func.count(case((GazetteIssue.status == "no_file", GazetteIssue.id))).label(
                    "issues_no_file"
                ),
                func.max(GazetteIssue.publication_date).label("latest_issue_date"),
            )
            .group_by(GazetteIssue.source_id)
            .subquery()
        )
        verified_file_counts = (
            select(
                GazetteIssue.source_id.label("source_id"),
                func.count(func.distinct(GazetteIssue.id)).label("issues_with_file"),
            )
            .join(Document, Document.gazette_issue_id == GazetteIssue.id)
            .where(Document.is_current.is_(True), Document.status == "verified")
            .group_by(GazetteIssue.source_id)
            .subquery()
        )
        statement = (
            select(
                Source,
                latest_status.label("last_run_status"),
                latest_attempt.label("last_attempt_at"),
                latest_success.label("last_success_at"),
                issue_counts.c.issues_total,
                verified_file_counts.c.issues_with_file,
                issue_counts.c.issues_no_file,
                issue_counts.c.latest_issue_date,
            )
            .outerjoin(issue_counts, issue_counts.c.source_id == Source.id)
            .outerjoin(verified_file_counts, verified_file_counts.c.source_id == Source.id)
            .where(Source.is_active.is_(True))
            .order_by(Source.code)
        )
        if code is not None:
            statement = statement.where(Source.code == code)
        rows = self.session.execute(statement).all()
        return [
            SourceStatusRecord(
                source=row[0],
                last_run_status=row.last_run_status,
                last_attempt_at=row.last_attempt_at,
                last_success_at=row.last_success_at,
                issues_total=row.issues_total,
                issues_with_file=row.issues_with_file,
                issues_no_file=row.issues_no_file,
                latest_issue_date=row.latest_issue_date,
            )
            for row in rows
        ]

    def latest_run(self, source_id, *, success_only: bool = False) -> CollectionRun | None:
        statement = select(CollectionRun).where(CollectionRun.source_id == source_id)
        if success_only:
            statement = statement.where(CollectionRun.status == "succeeded")
        return self.session.scalar(
            statement.order_by(CollectionRun.created_at.desc(), CollectionRun.id.desc()).limit(1)
        )
