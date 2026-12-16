"""Comportamento HTTP que não depende de infraestrutura: liveness, request_id e erros."""

import re
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import __version__
from app.main import create_app
from tests.conftest import make_settings

HEX32 = re.compile(r"[0-9a-f]{32}")


@pytest.fixture
def app() -> FastAPI:
    application = create_app(make_settings())

    @application.get("/boom")
    def boom() -> None:
        raise RuntimeError("falha interna com detalhe sensível")

    return application


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def test_health_reports_liveness_without_touching_dependencies(client: TestClient) -> None:
    # Postgres e Redis estão inalcançáveis nesta suíte e o /health continua 200.
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "ocr-api", "version": __version__}


def test_generates_request_id_when_client_sends_none(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert HEX32.fullmatch(response.headers["X-Request-ID"])


def test_echoes_a_valid_client_request_id(client: TestClient) -> None:
    response = client.get("/api/v1/health", headers={"X-Request-ID": "client-trace-0001"})
    assert response.headers["X-Request-ID"] == "client-trace-0001"


@pytest.mark.parametrize(
    "bad_id",
    ["curto", "x" * 129, 'com espaço e aspas"', "injeção; DROP TABLE", "a b c d e f g h"],
)
def test_replaces_a_request_id_outside_the_safe_alphabet(client: TestClient, bad_id: str) -> None:
    # Enviado como bytes (latin-1) para que o caso acentuado chegue ao servidor como um cliente
    # real poderia mandá-lo.
    response = client.get("/api/v1/health", headers=[(b"x-request-id", bad_id.encode("latin-1"))])
    returned = response.headers["X-Request-ID"]
    assert returned != bad_id
    assert HEX32.fullmatch(returned)


def test_unhandled_error_returns_500_with_request_id_and_no_internals(client: TestClient) -> None:
    response = client.get("/boom", headers={"X-Request-ID": "trace-for-error-1"})
    assert response.status_code == 500
    body = response.json()
    assert body == {
        "detail": "Internal Server Error",
        "code": "internal_error",
        "request_id": "trace-for-error-1",
    }
    assert response.headers["X-Request-ID"] == "trace-for-error-1"
    assert "sensível" not in response.text


def test_unknown_route_is_404_and_still_carries_request_id(client: TestClient) -> None:
    response = client.get("/api/v1/nao-existe")
    assert response.status_code == 404
    assert "X-Request-ID" in response.headers


def test_openapi_is_served_under_api_v1_and_lists_health_routes(client: TestClient) -> None:
    spec = client.get("/api/v1/openapi.json").json()
    assert {"/api/v1/health", "/api/v1/ready"} <= set(spec["paths"])
    assert client.get("/docs").status_code == 200
    assert client.get("/redoc").status_code == 200


def test_docs_can_be_disabled() -> None:
    application = create_app(make_settings(docs_enabled=False))
    with TestClient(application) as test_client:
        assert test_client.get("/docs").status_code == 404
        assert test_client.get("/api/v1/openapi.json").status_code == 404
