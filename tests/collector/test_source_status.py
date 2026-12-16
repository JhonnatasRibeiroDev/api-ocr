"""Source coverage status tests use only a disposable PostgreSQL database."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from testcontainers.community.postgres import PostgresContainer

from app.api.v1.controllers import sources as source_controller
from app.models import Document, GazetteIssue
from app.models.source import CollectionRun, Source
from app.repositories.source import SourceRepository
from app.services.source import SourceService

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("ARGOS_DOCKER_TESTS") != "1",
        reason="Defina ARGOS_DOCKER_TESTS=1 para usar Postgres descartável",
    ),
]


@pytest.fixture(scope="module")
def source_sessions() -> Iterator[sessionmaker[Session]]:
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
        engine = create_engine(url)
        yield sessionmaker(engine, expire_on_commit=False)
        engine.dispose()


def _new_source(code: str) -> Source:
    return Source(
        code=code,
        name="Test source",
        base_url="https://example.invalid",
        listing_url="https://example.invalid/list",
    )


def _new_issue(
    source_id,
    *,
    number: int,
    dup_seq: int,
    publication_date: date,
    status: str,
    file_count: int,
) -> GazetteIssue:
    return GazetteIssue(
        source_id=source_id,
        edition_key=f"test:{publication_date.year}:{number}:{dup_seq}",
        year=publication_date.year,
        number=number,
        publication_date=publication_date,
        dup_seq=dup_seq,
        status=status,
        file_count=file_count,
        no_file_since=(datetime(2026, 12, 1, tzinfo=timezone.utc) if status == "no_file" else None),
    )


def _new_document(issue: GazetteIssue, *, file_key: str, digest: str, **values) -> Document:
    return Document(
        gazette_issue=issue,
        file_key=file_key,
        sha256=digest * 64,
        storage_uri=f"bronze/test/{digest * 64}.pdf",
        bytes=100,
        page_count=1,
        fetched_at=datetime(2026, 12, 15, tzinfo=timezone.utc),
        **values,
    )


def _install_database_dependency(monkeypatch, source_sessions) -> None:
    from app import main
    from app.api.v1.controllers.sources import get_db

    def override_get_db():
        with source_sessions() as session:
            yield session

    main.app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(main, "engine", source_sessions.kw["bind"])


def test_status_counts_issues_not_files_and_uses_verified_current_documents(
    source_sessions, monkeypatch
) -> None:
    from app import main

    source_code = f"coverage-{uuid4().hex}"
    issue_date = date(2026, 12, 12)
    now = datetime(2026, 12, 15, 12, tzinfo=timezone.utc)
    with source_sessions.begin() as session:
        source = _new_source(source_code)
        session.add(source)
        session.flush()
        fetched = _new_issue(
            source.id,
            number=42,
            dup_seq=0,
            publication_date=issue_date,
            status="failed",
            file_count=2,
        )
        duplicate_no_file = _new_issue(
            source.id,
            number=42,
            dup_seq=1,
            publication_date=issue_date,
            status="no_file",
            file_count=0,
        )
        portal_file_without_verified_current = _new_issue(
            source.id,
            number=43,
            dup_seq=0,
            publication_date=date(2026, 12, 13),
            status="discovered",
            file_count=1,
        )
        session.add_all([fetched, duplicate_no_file, portal_file_without_verified_current])
        session.flush()
        session.add_all(
            [
                _new_document(
                    fetched,
                    file_key="main",
                    digest="1",
                    is_current=False,
                    status="verified",
                ),
                _new_document(
                    fetched,
                    file_key="main",
                    digest="2",
                    is_current=True,
                    status="verified",
                ),
                _new_document(
                    fetched,
                    file_key="annex",
                    digest="3",
                    is_current=True,
                    status="verified",
                ),
                _new_document(
                    portal_file_without_verified_current,
                    file_key="pending",
                    digest="4",
                    is_current=False,
                    status="quarantined",
                ),
            ]
        )
        session.add_all(
            [
                CollectionRun(
                    source_id=source.id,
                    run_type="discover",
                    status="succeeded",
                    started_at=now - timedelta(days=2),
                    finished_at=now - timedelta(days=2),
                ),
                CollectionRun(
                    source_id=source.id,
                    run_type="discover",
                    status="partial",
                    started_at=now - timedelta(hours=1),
                    finished_at=now - timedelta(minutes=30),
                    error_summary="sensitive-token-should-not-appear",
                ),
            ]
        )

    _install_database_dependency(monkeypatch, source_sessions)
    original_service = source_controller.SourceService
    monkeypatch.setattr(
        source_controller,
        "SourceService",
        lambda repository: original_service(repository, clock=lambda: now),
    )
    try:
        with TestClient(main.app) as client:
            response = client.get("/api/v1/sources/status", params={"source_code": source_code})
    finally:
        main.app.dependency_overrides.clear()

    assert response.status_code == 200
    item = response.json()["items"][0]
    assert item["last_run_status"] == "partial"
    assert datetime.fromisoformat(item["last_attempt_at"].replace("Z", "+00:00")) == (
        now - timedelta(hours=1)
    )
    assert datetime.fromisoformat(item["last_success_at"].replace("Z", "+00:00")) == (
        now - timedelta(days=2)
    )
    assert item["latest_issue_date"] == "2026-12-13"
    assert item["lag_seconds"] == 2 * 24 * 60 * 60
    assert item["coverage"] == {
        "issues_total": 3,
        "issues_with_file": 1,
        "issues_no_file": 1,
    }
    assert item["error_summary"] is None
    assert "sensitive-token" not in response.text


def test_status_does_not_infer_empty_historical_archive_from_missing_collection(
    source_sessions, monkeypatch
) -> None:
    from app import main
    from app.api.v1.controllers.sources import get_db

    source_code = f"empty-{uuid4().hex}"
    with source_sessions.begin() as session:
        source = _new_source(source_code)
        session.add(source)

    _install_database_dependency(monkeypatch, source_sessions)
    try:
        with TestClient(main.app) as client:
            response = client.get("/api/v1/sources/status", params={"source_code": source_code})
    finally:
        main.app.dependency_overrides.pop(get_db, None)

    item = response.json()["items"][0]
    assert item["last_run_status"] is None
    assert item["last_success_at"] is None
    assert item["last_attempt_at"] is None
    assert item["coverage"] is None
    assert item["latest_issue_date"] is None
    assert item["lag_seconds"] is None


def test_source_status_uses_one_query_for_multiple_sources(source_sessions, monkeypatch) -> None:
    from app import main
    from app.api.v1.controllers.sources import get_db

    codes = [f"batch-{uuid4().hex}" for _ in range(3)]
    with source_sessions.begin() as session:
        session.add_all([_new_source(code) for code in codes])

    _install_database_dependency(monkeypatch, source_sessions)
    select_statements: list[str] = []

    def count_select(_conn, _cursor, statement, _parameters, _context, _many):
        if statement.lstrip().upper().startswith("SELECT"):
            select_statements.append(statement)

    event.listen(source_sessions.kw["bind"], "before_cursor_execute", count_select)
    try:
        with TestClient(main.app) as client:
            response = client.get("/api/v1/sources/status")
    finally:
        event.remove(source_sessions.kw["bind"], "before_cursor_execute", count_select)
        main.app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 200
    assert set(codes).issubset({item["source_code"] for item in response.json()["items"]})
    assert len(select_statements) == 1


def test_source_service_clamps_future_latest_issue_lag_to_zero(source_sessions) -> None:
    source_code = f"future-{uuid4().hex}"
    future_date = date(2026, 12, 16)
    with source_sessions.begin() as session:
        source = _new_source(source_code)
        session.add(source)
        session.flush()
        session.add(
            _new_issue(
                source.id,
                number=55,
                dup_seq=0,
                publication_date=future_date,
                status="discovered",
                file_count=0,
            )
        )
    with source_sessions() as session:
        item = SourceService(
            SourceRepository(session), clock=lambda: datetime(2026, 12, 15, tzinfo=timezone.utc)
        ).status(source_code)[0]
    assert item.latest_issue_date == future_date
    assert item.lag_seconds == 0
