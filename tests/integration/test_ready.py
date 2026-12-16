from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import UNREACHABLE_REDIS_URL, make_settings


def test_ready_is_200_with_real_postgres_and_redis(postgres_url: str, redis_url: str) -> None:
    app = create_app(make_settings(database_url=postgres_url, redis_url=redis_url))
    with TestClient(app) as client:
        response = client.get("/api/v1/ready")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    assert body["checks"]["postgres"]["status"] == "up"
    assert body["checks"]["redis"]["status"] == "up"
    assert body["checks"]["postgres"]["error"] is None


def test_ready_pinpoints_the_dependency_that_is_down(postgres_url: str) -> None:
    app = create_app(make_settings(database_url=postgres_url, redis_url=UNREACHABLE_REDIS_URL))
    with TestClient(app) as client:
        response = client.get("/api/v1/ready")

    assert response.status_code == 503
    checks = response.json()["checks"]
    assert checks["postgres"]["status"] == "up"
    assert checks["redis"]["status"] == "down"
