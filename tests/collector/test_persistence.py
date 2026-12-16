"""Persistence tests use a disposable PostgreSQL container, never the configured DB."""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import date, datetime, timezone
from uuid import UUID

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from testcontainers.postgres import PostgresContainer

from app.models import Document, GazetteIssue
from app.models.source import Source

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("ARGOS_DOCKER_TESTS") != "1",
        reason="Defina ARGOS_DOCKER_TESTS=1 para usar Postgres descartável",
    ),
]


@pytest.fixture(scope="module")
def postgres_sessions():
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


@pytest.fixture
def db_session(postgres_sessions):
    connection = postgres_sessions.kw["bind"].connect()
    transaction = connection.begin()
    session = postgres_sessions(bind=connection)
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


def _source_id(session: Session) -> UUID:
    source = session.scalar(select(Source).where(Source.code == "alepi"))
    assert source is not None
    return source.id


def _issue(source_id: UUID, *, number: int = 229, dup_seq: int = 0, **values) -> GazetteIssue:
    return GazetteIssue(
        source_id=source_id,
        edition_key=f"alepi:2026:{number}",
        year=2026,
        number=number,
        publication_date=date(2026, 12, 2),
        dup_seq=dup_seq,
        **values,
    )


def _document(
    issue: GazetteIssue,
    *,
    file_key: str = "portal-file-key",
    sha: str = "a" * 64,
    current: bool = True,
    supersedes: Document | None = None,
    **values,
) -> Document:
    return Document(
        gazette_issue=issue,
        file_key=file_key,
        sha256=sha,
        storage_uri=f"bronze/alepi/2026/229/{sha}.pdf",
        bytes=1234,
        fetched_at=datetime(2026, 12, 3, tzinfo=timezone.utc),
        is_current=current,
        supersedes_document=supersedes,
        **values,
    )


def test_issue_identity_supports_duplicate_rows_and_zero_to_many_documents(db_session):
    session = db_session
    source_id = _source_id(session)
    first_issue = _issue(source_id)
    duplicate_issue = _issue(source_id, dup_seq=1)
    session.add_all([first_issue, duplicate_issue])
    session.flush()

    assert first_issue.status == "discovered"
    assert first_issue.documents == []
    assert duplicate_issue.id != first_issue.id

    main_file = _document(first_issue, file_key="main", sha="1" * 64, file_role="main")
    annex_file = _document(first_issue, file_key="annex", sha="2" * 64, file_role="annex")
    session.add_all([main_file, annex_file])
    session.flush()

    assert {document.file_role for document in first_issue.documents} == {"main", "annex"}


def test_issue_natural_key_is_unique_and_dup_seq_is_part_of_identity(db_session):
    session = db_session
    source_id = _source_id(session)
    session.add_all([_issue(source_id), _issue(source_id, dup_seq=1)])
    session.flush()

    with pytest.raises(IntegrityError):
        with session.begin_nested():
            session.add(_issue(source_id))
            session.flush()


def test_no_file_and_source_url_invariants_are_enforced(db_session):
    session = db_session
    source_id = _source_id(session)
    listed_without_file = _issue(
        source_id,
        number=230,
        status="no_file",
        no_file_since=datetime(2026, 12, 2, tzinfo=timezone.utc),
    )
    session.add(listed_without_file)
    session.flush()

    with pytest.raises(IntegrityError):
        with session.begin_nested():
            session.add(_issue(source_id, number=231, status="no_file"))
            session.flush()

    with pytest.raises(IntegrityError):
        with session.begin_nested():
            session.add(_issue(source_id, number=232, source_url="https://example.org/issue.pdf"))
            session.flush()


def test_document_versions_allow_one_current_file_and_preserve_history(db_session):
    session = db_session
    issue = _issue(_source_id(session))
    session.add(issue)
    session.flush()

    original = _document(issue, sha="3" * 64)
    session.add(original)
    session.flush()
    original.is_current = False
    replacement = _document(issue, sha="4" * 64, supersedes=original)
    session.add(replacement)
    session.flush()

    assert replacement.supersedes_document_id == original.id
    assert replacement.is_current
    assert not original.is_current


def test_document_constraints_reject_duplicate_current_and_bad_hash(db_session):
    session = db_session
    issue = _issue(_source_id(session))
    session.add(issue)
    session.flush()
    session.add(_document(issue, sha="5" * 64))
    session.flush()

    with pytest.raises(IntegrityError):
        with session.begin_nested():
            session.add(_document(issue, sha="6" * 64))
            session.flush()

    with pytest.raises(IntegrityError):
        with session.begin_nested():
            session.add(_document(issue, file_key="invalid-hash", sha="not-a-sha"))
            session.flush()
