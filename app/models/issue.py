from datetime import date, datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    SmallInteger,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.document import Document


class GazetteIssue(Base):
    __tablename__ = "gazette_issues"
    __table_args__ = (
        CheckConstraint("year BETWEEN 1900 AND 2200", name="year_range"),
        CheckConstraint("number > 0", name="number_positive"),
        CheckConstraint("dup_seq >= 0", name="dup_seq_nonnegative"),
        CheckConstraint(
            "issue_type IN ('ordinary','extraordinary','supplement','unknown')",
            name="issue_type_valid",
        ),
        CheckConstraint("legislature_number > 0", name="legislature_positive"),
        CheckConstraint("legislative_session > 0", name="session_positive"),
        CheckConstraint("page_count > 0", name="page_count_positive"),
        CheckConstraint(
            "status IN ('discovered','no_file','fetching','fetched','parsed','segmented',"
            "'extracted','needs_review','published','superseded','failed')",
            name="status_valid",
        ),
        CheckConstraint("file_count >= 0", name="file_count_nonnegative"),
        CheckConstraint("revalidation_count >= 0", name="revalidation_count_nonnegative"),
        CheckConstraint(
            "source_url_status IN ('available','unavailable','unverified')",
            name="source_url_status_valid",
        ),
        UniqueConstraint(
            "source_id",
            "year",
            "number",
            "publication_date",
            "dup_seq",
            name="uq_gazette_issues_identity",
        ),
        CheckConstraint(
            "supersedes_issue_id IS NULL OR supersedes_issue_id <> id",
            name="not_self_superseding",
        ),
        CheckConstraint(
            "status <> 'no_file' OR (file_count = 0 AND no_file_since IS NOT NULL)",
            name="no_file_consistent",
        ),
        CheckConstraint(
            "(source_url IS NOT NULL) = (source_url_status = 'available')",
            name="source_url_status_consistent",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid4, server_default=text("gen_random_uuid()")
    )
    source_id: Mapped[UUID] = mapped_column(ForeignKey("sources.id"), nullable=False)
    edition_key: Mapped[str] = mapped_column(Text, nullable=False)
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    publication_date: Mapped[date] = mapped_column(Date, nullable=False)
    dup_seq: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    issue_type: Mapped[str] = mapped_column(Text, nullable=False, server_default="ordinary")
    city: Mapped[str | None] = mapped_column(Text)
    state_code: Mapped[str] = mapped_column(CHAR(2), nullable=False, server_default="PI")
    year_label: Mapped[str | None] = mapped_column(Text)
    legislature_number: Mapped[int | None] = mapped_column(Integer)
    legislative_session: Mapped[int | None] = mapped_column(Integer)
    page_count: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="discovered")
    file_count: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    no_file_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_revalidated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revalidation_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    source_url: Mapped[str | None] = mapped_column(Text)
    source_url_status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default="unavailable"
    )
    supersedes_issue_id: Mapped[UUID | None] = mapped_column(ForeignKey("gazette_issues.id"))
    discovered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    documents: Mapped[list["Document"]] = relationship(back_populates="gazette_issue")
    supersedes_issue: Mapped["GazetteIssue | None"] = relationship(
        remote_side="GazetteIssue.id", foreign_keys=[supersedes_issue_id]
    )
