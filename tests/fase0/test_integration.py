import os
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.core.database import SessionLocal
from app.main import app
from app.models.source import CollectionRun, Source

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("ARGOS_INTEGRATION_TESTS") != "1",
        reason="Defina ARGOS_INTEGRATION_TESTS=1 com PostgreSQL e Redis disponíveis",
    ),
]


def test_source_status_with_real_postgres_and_readiness():
    source_code = f"test-{uuid4()}"
    with SessionLocal.begin() as db:
        source = Source(
            code=source_code,
            name="Teste",
            base_url="https://example.org",
            listing_url="https://example.org/list",
        )
        db.add(source)
        db.flush()
        source_id = source.id
        db.add(
            CollectionRun(
                source_id=source_id,
                run_type="discover",
                status="succeeded",
                finished_at=datetime.now(timezone.utc),
            )
        )
    try:
        with TestClient(app) as client:
            assert client.get("/api/v1/health/ready").status_code == 200
            response = client.get("/api/v1/sources/status", params={"source_code": source_code})
            assert response.status_code == 200
            item = response.json()["items"][0]
            assert item["source_code"] == source_code
            assert item["last_run_status"] == "succeeded"
            assert item["last_success_at"]
            assert item["coverage"] is None
            assert item["error_summary"] is None
    finally:
        with SessionLocal.begin() as db:
            db.execute(delete(CollectionRun).where(CollectionRun.source_id == source_id))
            db.execute(delete(Source).where(Source.id == source_id))
