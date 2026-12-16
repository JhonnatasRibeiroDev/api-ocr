"""O contrato OpenAPI congelado em docs/openapi.json e as regras que ele precisa cumprir."""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).parents[2]
CONTRACT = ROOT / "docs" / "openapi.json"

# Únicas rotas sem BearerAuth/ApiKeyAuth. Uma rota pública nova precisa ser decidida aqui.
PUBLIC_OPERATIONS = {
    "GET /api/v1/health",
    "GET /api/v1/ready",
    "POST /api/v1/auth/login",
    "POST /api/v1/auth/refresh",  # autentica pelo cookie de refresh
    "POST /api/v1/auth/logout",
}


@pytest.fixture(scope="module")
def spec() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(CONTRACT.read_text())
    return loaded


def operations(spec: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        f"{method.upper()} {path}": op
        for path, item in spec["paths"].items()
        for method, op in item.items()
    }


def test_the_frozen_contract_matches_the_running_api() -> None:
    """Falha se a API mudou e docs/openapi.json não: rode `python scripts/export_openapi.py`."""
    result = subprocess.run(  # noqa: S603  # comando fixo
        [sys.executable, str(ROOT / "scripts" / "export_openapi.py"), "--check"],
        capture_output=True,
        text=True,
        cwd=ROOT,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_every_route_lives_under_the_versioned_prefix(spec: dict[str, Any]) -> None:
    assert all(path.startswith("/api/v1/") for path in spec["paths"])


def test_only_the_expected_operations_are_public(spec: dict[str, Any]) -> None:
    public = {name for name, op in operations(spec).items() if not op.get("security")}
    assert public == PUBLIC_OPERATIONS


def test_protected_operations_accept_a_bearer_token_or_an_api_key(spec: dict[str, Any]) -> None:
    for name, op in operations(spec).items():
        if name in PUBLIC_OPERATIONS:
            continue
        schemes = {next(iter(requirement)) for requirement in op["security"]}
        assert schemes == {"BearerAuth", "ApiKeyAuth"}, name
        assert "401" in op["responses"], f"{name} não documenta 401"


def test_every_operation_is_described_and_uniquely_identified(spec: dict[str, Any]) -> None:
    ops = operations(spec)
    assert all(op.get("summary") for op in ops.values())
    ids = [op["operationId"] for op in ops.values()]
    assert len(ids) == len(set(ids))


def test_validation_errors_use_the_same_error_schema_as_everything_else(
    spec: dict[str, Any],
) -> None:
    schemas = spec["components"]["schemas"]
    assert "HTTPValidationError" not in schemas
    assert {"detail", "code", "request_id", "errors"} <= set(schemas["ErrorResponse"]["properties"])
    for name, op in operations(spec).items():
        content = op["responses"].get("422", {}).get("content")
        if content:
            ref = content["application/json"]["schema"]["$ref"]
            assert ref.endswith("/ErrorResponse"), name


def test_rate_limited_operations_document_429(spec: dict[str, Any]) -> None:
    """Todas as rotas autenticadas passam pelo rate limit padrão."""
    for name, op in operations(spec).items():
        if name not in PUBLIC_OPERATIONS:
            assert "429" in op["responses"], f"{name} não documenta 429"


def test_the_contract_never_exposes_secrets_or_internal_columns(spec: dict[str, Any]) -> None:
    text = json.dumps(spec)
    for forbidden in ("password_hash", "key_hash", "token_hash", "storage_key", "jwt_secret"):
        assert forbidden not in text, forbidden
