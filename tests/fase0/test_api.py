import hashlib

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient

from app.core.auth import require_admin
from app.core.config import settings
from app.main import create_app


@pytest.fixture
def client():
    app = create_app()

    @app.get("/test-admin", dependencies=[Depends(require_admin)])
    def admin():
        return {"ok": True}

    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def test_health_and_not_found_are_enveloped(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["data"] == {"status": "ok"}
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-trace-id"]
    missing = client.get("/does-not-exist")
    assert missing.status_code == 404
    assert missing.json()["success"] is False
    assert missing.json()["trace_id"] == missing.headers["x-trace-id"]


def test_admin_key_defaults_closed_and_checks_digest(client, monkeypatch):
    key = "test-key"
    monkeypatch.setattr(settings, "ADMIN_API_KEY_HASHES", hashlib.sha256(key.encode()).hexdigest())
    assert client.get("/test-admin").status_code == 401
    assert client.get("/test-admin", headers={"X-API-Key": "invalid"}).status_code == 401
    assert client.get("/test-admin", headers={"X-API-Key": key}).status_code == 200
    monkeypatch.setattr(settings, "ADMIN_API_KEY_HASHES", "")
    assert client.get("/test-admin", headers={"X-API-Key": key}).status_code == 401


def test_openapi_exposes_typed_sources(client):
    doc = client.get("/api/v1/openapi.json").json()
    schema = doc["paths"]["/api/v1/sources/status"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]
    assert "$ref" in schema
    assert "SourceStatusOut" in doc["components"]["schemas"]


def test_celery_ping_eager():
    from app.workers.maintenance import ping

    assert ping.apply().get() == "pong"


def test_pagination_contract():
    from app.core.pagination import PaginationParams
    from app.schemas.envelope import paginated_response

    assert PaginationParams(page=3, limit=20).offset == 40
    assert paginated_response([1], page=3, limit=20, total=41).meta.model_dump() == {
        "page": 3,
        "limit": 20,
        "total": 41,
        "pages": 3,
    }


def test_metrics_restricts_untrusted_clients_and_ignores_forwarded_headers(client, monkeypatch):
    monkeypatch.setattr(settings, "METRICS_ALLOWED_CIDRS", ["127.0.0.0/8"])
    response = client.get("/api/v1/metrics", headers={"X-Forwarded-For": "127.0.0.1"})
    assert response.status_code == 403
    monkeypatch.setattr(settings, "METRICS_ALLOWED_CIDRS", ["10.0.0.0/8"])
    with TestClient(create_app(), client=("10.1.2.3", 1234)) as allowed:
        response = allowed.get("/api/v1/metrics")
    assert response.status_code == 200
    assert "argos_http_requests_total" in response.text


def test_ready_returns_503_without_leaking_failure(client, monkeypatch):
    from app import main

    class BrokenEngine:
        def connect(self):
            raise RuntimeError("postgres://secret")

    monkeypatch.setattr(main, "engine", BrokenEngine())
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.headers["cache-control"] == "no-store"
    assert "secret" not in response.text


def test_sensitive_headers_and_query_are_not_logged(client, capsys):
    client.get(
        "/api/v1/health?token=query-secret",
        headers={
            "X-API-Key": "api-secret",
            "Authorization": "Bearer auth-secret",
            "Cookie": "session=cookie-secret",
        },
    )
    captured = capsys.readouterr()
    for secret in ("query-secret", "api-secret", "auth-secret", "cookie-secret"):
        assert secret not in captured.out + captured.err


def test_unexpected_error_is_sanitized(client):
    @client.app.get("/test-error")
    def broken():
        raise RuntimeError("sensitive database password")

    response = client.get("/test-error")
    assert response.status_code == 500
    assert response.json()["trace_id"] == response.headers["x-trace-id"]
    assert "sensitive database password" not in response.text


def test_openapi_snapshot():
    import json
    from pathlib import Path

    snapshot = Path(__file__).resolve().parents[2] / "docs" / "openapi.json"
    assert create_app().openapi() == json.loads(snapshot.read_text(encoding="utf-8"))
