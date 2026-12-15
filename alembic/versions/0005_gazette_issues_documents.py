"""Cria gazette_issues e documents conforme o modelo Silver.

Revision ID: 0005_gazette_issues_documents
Revises: 0004_pgvector
"""

from alembic import op
import sqlalchemy as sa

revision = "0005_gazette_issues_documents"
down_revision = "0004_pgvector"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "gazette_issues",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("edition_key", sa.Text(), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("publication_date", sa.Date(), nullable=False),
        sa.Column("dup_seq", sa.SmallInteger(), server_default="0", nullable=False),
        sa.Column("issue_type", sa.Text(), server_default="ordinary", nullable=False),
        sa.Column("city", sa.Text(), nullable=True),
        sa.Column("state_code", sa.CHAR(length=2), server_default="PI", nullable=False),
        sa.Column("year_label", sa.Text(), nullable=True),
        sa.Column("legislature_number", sa.Integer(), nullable=True),
        sa.Column("legislative_session", sa.Integer(), nullable=True),
        sa.Column("page_count", sa.Integer(), nullable=True),
        sa.Column("status", sa.Text(), server_default="discovered", nullable=False),
        sa.Column("file_count", sa.SmallInteger(), server_default="0", nullable=False),
        sa.Column("no_file_since", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_revalidated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revalidation_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("source_url_status", sa.Text(), server_default="unavailable", nullable=False),
        sa.Column("supersedes_issue_id", sa.Uuid(), nullable=True),
        sa.Column(
            "discovered_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "last_seen_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("year BETWEEN 1900 AND 2200", name="ck_gazette_issues_year_range"),
        sa.CheckConstraint("number > 0", name="ck_gazette_issues_number_positive"),
        sa.CheckConstraint("dup_seq >= 0", name="ck_gazette_issues_dup_seq_nonnegative"),
        sa.CheckConstraint(
            "issue_type IN ('ordinary','extraordinary','supplement','unknown')",
            name="ck_gazette_issues_issue_type_valid",
        ),
        sa.CheckConstraint("legislature_number > 0", name="ck_gazette_issues_legislature_positive"),
        sa.CheckConstraint("legislative_session > 0", name="ck_gazette_issues_session_positive"),
        sa.CheckConstraint("page_count > 0", name="ck_gazette_issues_page_count_positive"),
        sa.CheckConstraint(
            "status IN ('discovered','no_file','fetching','fetched','parsed','segmented',"
            "'extracted','needs_review','published','superseded','failed')",
            name="ck_gazette_issues_status_valid",
        ),
        sa.CheckConstraint("file_count >= 0", name="ck_gazette_issues_file_count_nonnegative"),
        sa.CheckConstraint(
            "revalidation_count >= 0",
            name="ck_gazette_issues_revalidation_count_nonnegative",
        ),
        sa.CheckConstraint(
            "source_url_status IN ('available','unavailable','unverified')",
            name="ck_gazette_issues_source_url_status_valid",
        ),
        sa.CheckConstraint(
            "supersedes_issue_id IS NULL OR supersedes_issue_id <> id",
            name="ck_gazette_issues_not_self_superseding",
        ),
        sa.CheckConstraint(
            "status <> 'no_file' OR (file_count = 0 AND no_file_since IS NOT NULL)",
            name="ck_gazette_issues_no_file_consistent",
        ),
        sa.CheckConstraint(
            "(source_url IS NOT NULL) = (source_url_status = 'available')",
            name="ck_gazette_issues_source_url_status_consistent",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"], ["sources.id"], name="fk_gazette_issues_source_id_sources"
        ),
        sa.ForeignKeyConstraint(
            ["supersedes_issue_id"],
            ["gazette_issues.id"],
            name="fk_gazette_issues_supersedes_issue_id_gazette_issues",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_gazette_issues"),
        sa.UniqueConstraint(
            "source_id",
            "year",
            "number",
            "publication_date",
            "dup_seq",
            name="uq_gazette_issues_identity",
        ),
    )
    op.create_table(
        "documents",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("gazette_issue_id", sa.Uuid(), nullable=False),
        sa.Column("file_key", sa.Text(), nullable=False),
        sa.Column("portal_file_hash", sa.CHAR(length=32), nullable=True),
        sa.Column("sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("storage_uri", sa.Text(), nullable=False),
        sa.Column("original_filename", sa.Text(), nullable=True),
        sa.Column("file_role", sa.Text(), server_default="unknown", nullable=False),
        sa.Column("file_ordinal", sa.SmallInteger(), server_default="1", nullable=False),
        sa.Column("media_type", sa.Text(), server_default="application/pdf", nullable=False),
        sa.Column("bytes", sa.BigInteger(), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=True),
        sa.Column("pdf_created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.Text(), server_default="verified", nullable=False),
        sa.Column("quarantine_reason", sa.Text(), nullable=True),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("source_url_status", sa.Text(), server_default="unavailable", nullable=False),
        sa.Column("is_current", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("supersedes_document_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "portal_file_hash IS NULL OR portal_file_hash ~ '^[0-9a-f]{32}$'",
            name="ck_documents_portal_file_hash_format",
        ),
        sa.CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="ck_documents_sha256_format"),
        sa.CheckConstraint(
            "file_role IN ('main','annex','part','extra','unknown')",
            name="ck_documents_file_role_valid",
        ),
        sa.CheckConstraint("file_ordinal >= 1", name="ck_documents_file_ordinal_positive"),
        sa.CheckConstraint("bytes > 0", name="ck_documents_bytes_positive"),
        sa.CheckConstraint("page_count > 0", name="ck_documents_page_count_positive"),
        sa.CheckConstraint(
            "status IN ('verified','quarantined')", name="ck_documents_status_valid"
        ),
        sa.CheckConstraint(
            "source_url_status IN ('available','unavailable','unverified')",
            name="ck_documents_source_url_status_valid",
        ),
        sa.CheckConstraint(
            "NOT is_current OR status = 'verified'",
            name="ck_documents_current_document_verified",
        ),
        sa.CheckConstraint(
            "(source_url IS NOT NULL) = (source_url_status = 'available')",
            name="ck_documents_source_url_status_consistent",
        ),
        sa.CheckConstraint(
            "supersedes_document_id IS NULL OR supersedes_document_id <> id",
            name="ck_documents_not_self_superseding",
        ),
        sa.ForeignKeyConstraint(
            ["gazette_issue_id"],
            ["gazette_issues.id"],
            name="fk_documents_gazette_issue_id_gazette_issues",
        ),
        sa.ForeignKeyConstraint(
            ["supersedes_document_id"],
            ["documents.id"],
            name="fk_documents_supersedes_document_id_documents",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_documents"),
        sa.UniqueConstraint("gazette_issue_id", "sha256", name="uq_documents_issue_sha256"),
    )
    op.create_index(
        "uq_documents_current_file",
        "documents",
        ["gazette_issue_id", "file_key"],
        unique=True,
        postgresql_where=sa.text("is_current"),
    )
    op.create_index("ix_documents_portal_hash", "documents", ["portal_file_hash"])
    op.create_index("ix_documents_sha256", "documents", ["sha256"])


def downgrade() -> None:
    op.drop_index("ix_documents_sha256", table_name="documents")
    op.drop_index("ix_documents_portal_hash", table_name="documents")
    op.drop_index("uq_documents_current_file", table_name="documents")
    op.drop_table("documents")
    op.drop_table("gazette_issues")
