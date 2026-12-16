from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from app.domain.users import UserRole
from app.security.tokens import hash_token
from tests.integration.conftest import PASSWORD, Api

KEYS = "/api/v1/api-keys"


def _create_key(api: Api, headers: dict[str, str], **body: object) -> dict[str, object]:
    payload = {"name": "integração", "scopes": ["documents:read"], **body}
    response = api.client.post(KEYS, headers=headers, json=payload)
    assert response.status_code == 201, response.text
    created: dict[str, object] = response.json()
    return created


class TestUserManagement:
    def test_admin_creates_a_user_who_can_then_log_in(self, api: Api) -> None:
        admin = api.headers_for("admin@example.com", UserRole.ADMIN)
        response = api.client.post(
            "/api/v1/users",
            headers=admin,
            json={"email": "Nova@Example.com", "password": PASSWORD},
        )
        assert response.status_code == 201
        assert response.json()["email"] == "nova@example.com"
        assert response.json()["role"] == "user"
        assert "password" not in response.text
        assert "$argon2" not in response.text
        assert api.login("nova@example.com").status_code == 200

    def test_duplicate_email_is_409(self, api: Api) -> None:
        admin = api.headers_for("admin@example.com", UserRole.ADMIN)
        api.create_user("ana@example.com")
        response = api.client.post(
            "/api/v1/users", headers=admin, json={"email": "ANA@example.com", "password": PASSWORD}
        )
        assert response.status_code == 409
        assert response.json()["code"] == "email_already_exists"

    @pytest.mark.parametrize("password", ["curta", "a" * 129])
    def test_password_length_is_enforced(self, api: Api, password: str) -> None:
        admin = api.headers_for("admin@example.com", UserRole.ADMIN)
        response = api.client.post(
            "/api/v1/users", headers=admin, json={"email": "x@example.com", "password": password}
        )
        assert response.status_code == 422

    def test_regular_users_cannot_manage_users(self, api: Api) -> None:
        user = api.headers_for("ana@example.com")
        body = {"email": "x@example.com", "password": PASSWORD, "role": "admin"}
        assert api.client.post("/api/v1/users", headers=user, json=body).status_code == 403
        assert api.client.get("/api/v1/users", headers=user).status_code == 403
        other = api.create_user("bia@example.com")
        patch = api.client.patch(f"/api/v1/users/{other.id}", headers=user, json={"role": "admin"})
        assert patch.status_code == 403
        assert patch.json()["code"] == "insufficient_scope"

    def test_anonymous_cannot_list_users(self, api: Api) -> None:
        assert api.client.get("/api/v1/users").status_code == 401

    def test_listing_is_paginated(self, api: Api) -> None:
        admin = api.headers_for("admin@example.com", UserRole.ADMIN)
        for i in range(4):
            api.create_user(f"u{i}@example.com")
        page = api.client.get("/api/v1/users?limit=2&offset=1", headers=admin).json()
        assert page["total"] == 5
        assert page["limit"] == 2
        assert page["offset"] == 1
        assert len(page["items"]) == 2

    @pytest.mark.parametrize("query", ["limit=0", "limit=101", "offset=-1", "limit=abc"])
    def test_invalid_pagination_is_422(self, api: Api, query: str) -> None:
        admin = api.headers_for("admin@example.com", UserRole.ADMIN)
        assert api.client.get(f"/api/v1/users?{query}", headers=admin).status_code == 422

    def test_deactivating_a_user_kills_their_sessions_and_keys(self, api: Api) -> None:
        admin = api.headers_for("admin@example.com", UserRole.ADMIN)
        ana = api.create_user("ana@example.com")
        api.login("ana@example.com")  # deixa um refresh token ativo no cookie
        ana_headers = api.headers_for("ana@example.com")
        secret = str(_create_key(api, ana_headers)["key"])
        api.client.cookies.clear()

        response = api.client.patch(
            f"/api/v1/users/{ana.id}", headers=admin, json={"is_active": False}
        )
        assert response.status_code == 200
        assert response.json()["is_active"] is False
        assert api.client.get("/api/v1/auth/me", headers=ana_headers).status_code == 401
        assert api.client.get("/api/v1/documents", headers={"X-API-Key": secret}).status_code == 401
        with api.sessions() as session:
            owned, active = session.execute(
                text(
                    "SELECT count(*), count(*) FILTER (WHERE revoked_at IS NULL) "
                    "FROM refresh_tokens WHERE user_id = :u"
                ),
                {"u": ana.id},
            ).one()
        assert owned >= 1, "o teste só vale se a Ana tinha sessões para revogar"
        assert active == 0

    def test_an_admin_cannot_lock_themselves_out(self, api: Api) -> None:
        admin = api.headers_for("admin@example.com", UserRole.ADMIN)
        me = api.client.get("/api/v1/auth/me", headers=admin).json()["id"]
        for body in ({"is_active": False}, {"role": "user"}):
            response = api.client.patch(f"/api/v1/users/{me}", headers=admin, json=body)
            assert response.status_code == 409
            assert response.json()["code"] == "cannot_modify_self"

    def test_patching_an_unknown_user_is_404(self, api: Api) -> None:
        admin = api.headers_for("admin@example.com", UserRole.ADMIN)
        response = api.client.patch(
            "/api/v1/users/00000000-0000-4000-8000-000000000000", headers=admin, json={}
        )
        assert response.status_code == 404

    def test_unknown_fields_cannot_smuggle_a_role_or_password_hash(self, api: Api) -> None:
        """Mass assignment: campos fora do contrato não podem chegar ao modelo."""
        admin = api.headers_for("admin@example.com", UserRole.ADMIN)
        ana = api.create_user("ana@example.com")
        api.client.patch(
            f"/api/v1/users/{ana.id}",
            headers=admin,
            json={"password_hash": "x", "id": "00000000-0000-4000-8000-000000000000"},
        )
        with api.sessions() as session:
            stored = session.execute(
                text("SELECT id::text, password_hash FROM users WHERE email='ana@example.com'")
            ).one()
        assert stored.id == str(ana.id)
        assert stored.password_hash.startswith("$argon2id$")


class TestApiKeyLifecycle:
    def test_the_secret_is_shown_once_and_stored_only_as_a_hash(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        created = _create_key(api, headers, name="CI")
        secret = str(created["key"])
        assert secret.startswith("ocr_")
        assert str(created["prefix"]) in secret

        listed = api.client.get(KEYS, headers=headers)
        assert listed.status_code == 200
        assert secret not in listed.text
        assert "key_hash" not in listed.text
        assert "key" not in listed.json()[0]

        with api.sessions() as session:
            stored = session.execute(text("SELECT key_hash FROM api_keys")).scalar_one()
        assert stored == hash_token(secret)
        assert secret not in stored

    def test_creation_response_is_not_cacheable(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        response = api.client.post(
            KEYS, headers=headers, json={"name": "k", "scopes": ["documents:read"]}
        )
        assert response.headers["cache-control"] == "no-store"

    def test_a_key_authenticates_requests(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        secret = str(_create_key(api, headers)["key"])
        response = api.client.get("/api/v1/documents", headers={"X-API-Key": secret})
        assert response.status_code == 200
        listed = api.client.get(KEYS, headers=headers).json()
        assert listed[0]["last_used_at"] is not None

    def test_scopes_are_enforced(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        read_only = {"X-API-Key": str(_create_key(api, headers, scopes=["documents:read"])["key"])}
        assert api.client.get("/api/v1/documents", headers=read_only).status_code == 200
        denied = api.upload(read_only, b"%PDF-1.4")
        assert denied.status_code == 403
        assert denied.json()["code"] == "insufficient_scope"
        # documents:read não dá acesso a jobs.
        assert api.client.get("/api/v1/jobs", headers=read_only).status_code == 403

    @pytest.mark.parametrize("scope", ["admin", "api_keys:manage", "inventado", ""])
    def test_a_key_can_never_be_given_admin_or_key_management(self, api: Api, scope: str) -> None:
        headers = api.headers_for("ana@example.com")
        response = api.client.post(KEYS, headers=headers, json={"name": "k", "scopes": [scope]})
        assert response.status_code == 422

    def test_a_key_cannot_create_or_list_keys(self, api: Api) -> None:
        """Se uma chave vazar, ela não pode gerar outras chaves mais poderosas nem persistir."""
        headers = api.headers_for("ana@example.com")
        key = {
            "X-API-Key": str(
                _create_key(api, headers, scopes=["documents:write", "jobs:read"])["key"]
            )
        }
        assert api.client.get(KEYS, headers=key).status_code == 403
        assert (
            api.client.post(
                KEYS, headers=key, json={"name": "k", "scopes": ["documents:read"]}
            ).status_code
            == 403
        )

    def test_an_admins_key_gets_no_admin_powers(self, api: Api) -> None:
        admin = api.headers_for("admin@example.com", UserRole.ADMIN)
        key = {"X-API-Key": str(_create_key(api, admin, scopes=["documents:read"])["key"])}
        assert api.client.get("/api/v1/users", headers=key).status_code == 403

    def test_revoked_key_stops_working_immediately(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        created = _create_key(api, headers)
        key = {"X-API-Key": str(created["key"])}
        assert api.client.get("/api/v1/documents", headers=key).status_code == 200

        assert api.client.delete(f"{KEYS}/{created['id']}", headers=headers).status_code == 204
        rejected = api.client.get("/api/v1/documents", headers=key)
        assert rejected.status_code == 401
        assert rejected.json()["code"] == "invalid_api_key"
        # Revogar de novo é idempotente.
        assert api.client.delete(f"{KEYS}/{created['id']}", headers=headers).status_code == 204

    def test_expired_key_is_rejected(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        created = _create_key(api, headers, expires_in_days=1)
        assert created["expires_at"] is not None
        with api.sessions() as session:
            session.execute(
                text("UPDATE api_keys SET expires_at = :t"),
                {"t": datetime.now(UTC) - timedelta(seconds=1)},
            )
            session.commit()
        response = api.client.get("/api/v1/documents", headers={"X-API-Key": str(created["key"])})
        assert response.status_code == 401

    @pytest.mark.parametrize(
        "mutate",
        [
            lambda s: s[:-1] + ("A" if s[-1] != "A" else "B"),  # um caractere errado no segredo
            lambda s: s.rsplit("_", 1)[0] + "_" + "x" * 43,  # segredo inventado, prefixo válido
            lambda s: "ocr_deadbeef_" + s.rsplit("_", 1)[1],  # prefixo inexistente
            lambda s: s.upper(),
            lambda s: "Bearer " + s,
            lambda s: s[:-1],  # truncada
            lambda s: s + "x",  # com sobra
        ],
        ids=[
            "wrong-char",
            "forged-secret",
            "unknown-prefix",
            "uppercased",
            "bearer-prefix",
            "short",
            "long",
        ],
    )
    def test_malformed_or_forged_keys_are_rejected_with_one_error(self, api: Api, mutate) -> None:  # type: ignore[no-untyped-def]
        headers = api.headers_for("ana@example.com")
        secret = str(_create_key(api, headers)["key"])
        response = api.client.get("/api/v1/documents", headers={"X-API-Key": mutate(secret)})
        assert response.status_code == 401
        assert response.json()["code"] == "invalid_api_key"

    def test_an_empty_key_header_counts_as_no_credential(self, api: Api) -> None:
        response = api.client.get("/api/v1/documents", headers={"X-API-Key": ""})
        assert response.status_code == 401
        assert response.json()["code"] == "authentication_required"

    def test_keys_belong_to_their_owner(self, api: Api) -> None:
        ana = api.headers_for("ana@example.com")
        bia = api.headers_for("bia@example.com")
        created = _create_key(api, ana)

        assert api.client.get(KEYS, headers=bia).json() == []
        # Bia não consegue revogar a chave da Ana, nem descobrir que ela existe.
        response = api.client.delete(f"{KEYS}/{created['id']}", headers=bia)
        assert response.status_code == 404
        assert (
            api.client.get(
                "/api/v1/documents", headers={"X-API-Key": str(created["key"])}
            ).status_code
            == 200
        )

    def test_api_key_wins_over_a_bearer_when_both_are_sent(self, api: Api) -> None:
        """Uma chave inválida não pode ser 'salva' por um Bearer válido enviado junto."""
        headers = api.headers_for("ana@example.com")
        response = api.client.get(
            "/api/v1/documents", headers={**headers, "X-API-Key": "ocr_deadbeef_" + "x" * 43}
        )
        assert response.status_code == 401

    @pytest.mark.parametrize(
        "body",
        [
            {"name": "", "scopes": ["documents:read"]},
            {"name": "k", "scopes": []},
            {"name": "k"},
            {"name": "x" * 101, "scopes": ["documents:read"]},
            {"name": "k", "scopes": ["documents:read"], "expires_in_days": 0},
            {"name": "k", "scopes": ["documents:read"], "expires_in_days": 366},
        ],
    )
    def test_invalid_key_requests_are_422(self, api: Api, body: dict[str, object]) -> None:
        headers = api.headers_for("ana@example.com")
        assert api.client.post(KEYS, headers=headers, json=body).status_code == 422
