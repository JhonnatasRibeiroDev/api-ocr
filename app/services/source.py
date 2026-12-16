from collections.abc import Callable
from datetime import datetime, timezone

from app.repositories.source import SourceRepository
from app.schemas.source import Coverage, SourceStatusOut


class SourceService:
    def __init__(
        self,
        repository: SourceRepository,
        *,
        clock: Callable[[], datetime] | None = None,
    ):
        self.repository = repository
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def status(self, code: str | None) -> list[SourceStatusOut]:
        result = []
        now = self.clock()
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        today_utc = now.astimezone(timezone.utc).date()
        for row in self.repository.status_rows(code):
            coverage = None
            lag_seconds = None
            if row.issues_total is not None:
                coverage = Coverage(
                    issues_total=row.issues_total,
                    issues_with_file=row.issues_with_file or 0,
                    issues_no_file=row.issues_no_file or 0,
                )
                if row.latest_issue_date is not None:
                    lag_seconds = max(
                        0,
                        (today_utc - row.latest_issue_date).days * 24 * 60 * 60,
                    )
            result.append(
                SourceStatusOut(
                    source_code=row.source.code,
                    listing_url=row.source.listing_url,
                    last_run_status=row.last_run_status,
                    last_attempt_at=row.last_attempt_at,
                    last_success_at=row.last_success_at,
                    latest_issue_date=row.latest_issue_date,
                    lag_seconds=lag_seconds,
                    coverage=coverage,
                    # Erros internos podem conter URLs, dados pessoais ou credenciais.
                    error_summary=None,
                )
            )
        return result
