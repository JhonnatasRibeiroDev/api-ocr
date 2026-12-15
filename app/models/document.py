from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    CHAR,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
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
    from app.models.issue import GazetteIssue


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint(
            "portal_file_hash IS NULL OR portal_file_hash ~ '^[0-9a-f]{32}$'",
            name="portal_file_hash_format",
        ),
        CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="sha256_format"),
        CheckConstraint(
            "file_role IN ('main','annex','part','extra','unknown')", name="file_role_valid"
        ),
        CheckConstraint("file_ordinal >= 1", name="file_ordinal_positive"),
        CheckConstraint("bytes > 0", name="bytes_positive"),
        CheckConstraint("page_count > 0", name="page_count_positive"),
        CheckConstraint("status IN ('verified','quarantined')", name="status_valid"),
        CheckConstraint(
            "source_url_status IN ('available','unavailable','unverified')",
            name="source_url_status_valid",
        ),
        UniqueConstraint("gazette_issue_id", "sha256", name="uq_documents_issue_sha256"),
        CheckConstraint("NOT is_current OR status = 'verified'", name="current_document_verified"),
        CheckConstraint(
            "(source_url IS NOT NULL) = (source_url_status = 'available')",
            name="source_url_status_consistent",
        ),
        CheckConstraint(
            "supersedes_document_id IS NULL OR supersedes_document_id <> id",
            name="not_self_superseding",
        ),
        Index(
            "uq_documents_current_file",
            "gazette_issue_id",
            "file_key",
            unique=True,
            postgresql_where=text("is_current"),
        ),
        Index("ix_documents_portal_hash", "portal_file_hash"),
        Index("ix_documents_sha256", "sha256"),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid4, server_default=text("gen_random_uuid()")
    )
    gazette_issue_id: Mapped[UUID] = mapped_column(ForeignKey("gazette_issues.id"), nullable=False)
    file_key: Mapped[str] = mapped_column(Text, nullable=False)
    portal_file_hash: Mapped[str | None] = mapped_column(CHAR(32))
    sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    storage_uri: Mapped[str] = mapped_column(Text, nullable=False)
    original_filename: Mapped[str | None] = mapped_column(Text)
    file_role: Mapped[str] = mapped_column(Text, nullable=False, server_default="unknown")
    file_ordinal: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="1")
    media_type: Mapped[str] = mapped_column(Text, nullable=False, server_default="application/pdf")
    bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    page_count: Mapped[int | None] = mapped_column(Integer)
    pdf_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="verified")
    quarantine_reason: Mapped[str | None] = mapped_column(Text)
    source_url: Mapped[str | None] = mapped_column(Text)
    source_url_status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default="unavailable"
    )
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    supersedes_document_id: Mapped[UUID | None] = mapped_column(ForeignKey("documents.id"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    gazette_issue: Mapped["GazetteIssue"] = relationship(back_populates="documents")
    supersedes_document: Mapped["Document | None"] = relationship(
        remote_side="Document.id", foreign_keys=[supersedes_document_id]
    )
