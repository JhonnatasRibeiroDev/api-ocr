"""Readiness com dependências realmente fora do ar (porta 1 recusa conexão): sem mocks."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import make_settings


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app(make_settings())) as test_client:
        yield test_client


def test_ready_is_503_when_both_dependencies_are_down(client: TestClient) -> None:
    response = client.get("/api/v1/ready")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert body["checks"]["postgres"]["status"] == "down"
    assert body["checks"]["redis"]["status"] == "down"


def test_ready_exposes_only_the_error_type_never_connection_details(client: TestClient) -> None:
    text = client.get("/api/v1/ready").text
    assert "OperationalError" in text
    for secret in ("s3cret-pw", "127.0.0.1", "user:", "5432", "refused"):
        assert secret not in text


def test_ready_documents_the_503_schema_in_openapi(client: TestClient) -> None:
    spec = client.get("/api/v1/openapi.json").json()
    assert "503" in spec["paths"]["/api/v1/ready"]["get"]["responses"]
