"""Todo erro da API tem o mesmo formato, de qualquer origem."""

import pytest

from tests.factories import make_pdf
from tests.integration.conftest import PASSWORD, Api


def assert_error_shape(body: dict[str, object]) -> None:
    assert isinstance(body["detail"], str)
    assert isinstance(body["code"], str)
    assert "request_id" in body


def test_validation_errors_list_the_fields_but_never_echo_the_input(api: Api) -> None:
    response = api.client.post(
        "/api/v1/auth/login", json={"email": "nao-e-email", "password": PASSWORD}
    )
    assert response.status_code == 422
    body = response.json()
    assert_error_shape(body)
    assert body["code"] == "validation_error"
    assert [e["loc"] for e in body["errors"]] == [["body", "email"]]
    assert set(body["errors"][0]) == {"loc", "msg", "type"}
    assert PASSWORD not in response.text  # o que o cliente enviou não volta na resposta


def test_a_missing_upload_file_is_a_validation_error(api: Api) -> None:
    headers = api.headers_for("ana@example.com")
    response = api.client.post("/api/v1/documents", headers=headers, data={"dpi": "300"})
    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"
    assert response.json()["errors"][0]["loc"] == ["body", "file"]


def test_unknown_form_fields_name_the_offender(api: Api) -> None:
    headers = api.headers_for("ana@example.com")
    response = api.upload(headers, make_pdf(marker="u"), lenguage="por")
    assert response.status_code == 422
    assert response.json()["code"] == "unknown_form_field"
    assert "lenguage" in response.json()["detail"]
    assert api.queue_length() == 0


@pytest.mark.parametrize(
    ("method", "path", "status", "code"),
    [
        ("GET", "/api/v1/nao-existe", 404, "route_not_found"),
        ("DELETE", "/api/v1/health", 405, "method_not_allowed"),
        ("PUT", "/api/v1/auth/login", 405, "method_not_allowed"),
    ],
)
def test_routing_errors_follow_the_format_too(
    api: Api, method: str, path: str, status: int, code: str
) -> None:
    response = api.client.request(method, path)
    assert response.status_code == status
    assert_error_shape(response.json())
    assert response.json()["code"] == code


def test_a_malformed_json_body_is_a_clean_error(api: Api) -> None:
    response = api.client.post(
        "/api/v1/auth/login", content=b'{"email": ', headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 422
    assert_error_shape(response.json())


def test_the_request_id_in_the_body_matches_the_response_header(api: Api) -> None:
    response = api.client.get("/api/v1/auth/me", headers={"X-Request-ID": "trace-me-0001"})
    assert response.status_code == 401
    assert response.json()["request_id"] == "trace-me-0001" == response.headers["x-request-id"]


def test_every_error_response_carries_the_request_id(api: Api) -> None:
    for response in (
        api.client.get("/api/v1/nao-existe"),
        api.client.post("/api/v1/auth/login", json={}),
        api.client.get("/api/v1/auth/me"),
    ):
        assert response.json()["request_id"], response.text
