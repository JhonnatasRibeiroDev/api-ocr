import base64
import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from http.cookies import SimpleCookie

import jwt
import pytest
from sqlalchemy import text

from app.domain.users import UserRole
from app.security.tokens import hash_token
from tests.conftest import TEST_JWT_SECRET
from tests.integration.conftest import PASSWORD, Api


def _cookie_attributes(response) -> dict[str, str]:  # type: ignore[no-untyped-def]
    header = response.headers["set-cookie"]
    cookie = SimpleCookie()
    cookie.load(header)
    morsel = cookie["refresh_token"]
    attrs = {k.lower(): str(v) for k, v in morsel.items() if v}
    attrs["value"] = morsel.value
    return attrs


class TestLogin:
    def test_success_returns_access_token_user_and_a_hardened_refresh_cookie(
        self, api: Api
    ) -> None:
        api.create_user("ana@example.com")
        response = api.login("ana@example.com")

        assert response.status_code == 200
        body = response.json()
        assert body["token_type"] == "bearer"
        assert body["expires_in"] == 15 * 60
        assert body["user"]["email"] == "ana@example.com"
        assert "password" not in response.text
        assert response.headers["cache-control"] == "no-store"

        cookie = _cookie_attributes(response)
        assert "httponly" in cookie
        assert cookie["samesite"].lower() == "strict"
        assert cookie["path"] == "/api/v1/auth"  # o navegador não o envia para outras rotas
        assert int(cookie["max-age"]) == 7 * 86400
        assert "refresh_token" not in body
        assert cookie["value"] not in response.text

    def test_cookie_is_secure_by_default_in_production_settings(self, make_api) -> None:  # type: ignore[no-untyped-def]
        api = make_api(auth_cookie_secure=True)
        api.create_user("ana@example.com")
        assert "secure" in _cookie_attributes(api.login("ana@example.com"))

    def test_login_is_case_insensitive_on_email(self, api: Api) -> None:
        api.create_user("Ana@Example.com")
        assert api.login("ANA@EXAMPLE.COM").status_code == 200

    def test_wrong_password_and_unknown_user_are_indistinguishable(self, api: Api) -> None:
        api.create_user("ana@example.com")
        wrong = api.login("ana@example.com", "senha-errada-123456")
        unknown = api.login("ninguem@example.com", "senha-errada-123456")

        assert wrong.status_code == unknown.status_code == 401
        assert wrong.json()["detail"] == unknown.json()["detail"]
        assert wrong.json()["code"] == unknown.json()["code"] == "invalid_credentials"
        assert "set-cookie" not in wrong.headers

    def test_inactive_user_cannot_log_in(self, api: Api) -> None:
        user = api.create_user("ana@example.com")
        with api.sessions() as session:
            session.execute(
                text("UPDATE users SET is_active = false WHERE id = :i"), {"i": user.id}
            )
            session.commit()
        response = api.login("ana@example.com")
        assert response.status_code == 401
        assert response.json()["code"] == "invalid_credentials"  # sem revelar que a conta existe

    def test_password_is_stored_as_argon2id_never_in_clear(self, api: Api) -> None:
        api.create_user("ana@example.com")
        with api.sessions() as session:
            stored = session.execute(text("SELECT password_hash FROM users")).scalar_one()
        assert stored.startswith("$argon2id$")
        assert PASSWORD not in stored

    @pytest.mark.parametrize(
        "payload",
        [
            {},
            {"email": "x"},
            {"email": "a@b.co"},
            {"password": "x"},
            {"email": "a@b.co", "password": ""},
            {"email": "a@b.co", "password": "x" * 129},
            {"email": ["a@b.co"], "password": "x"},
        ],
    )
    def test_malformed_bodies_are_422(self, api: Api, payload: dict[str, object]) -> None:
        assert api.client.post("/api/v1/auth/login", json=payload).status_code == 422


class TestAccessToken:
    def test_me_with_a_valid_token(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        response = api.client.get("/api/v1/auth/me", headers=headers)
        assert response.status_code == 200
        assert response.json()["email"] == "ana@example.com"

    def test_no_credentials_is_401_with_authenticate_header(self, api: Api) -> None:
        response = api.client.get("/api/v1/auth/me")
        assert response.status_code == 401
        assert response.json()["code"] == "authentication_required"
        assert response.headers["www-authenticate"] == "Bearer"

    def test_expired_token_is_rejected(self, api: Api) -> None:
        user = api.create_user("ana@example.com")
        old = datetime.now(UTC) - timedelta(hours=1)
        token = jwt.encode(
            {"sub": str(user.id), "role": "user", "type": "access", "iat": old,
             "exp": old + timedelta(minutes=15)},
            TEST_JWT_SECRET, algorithm="HS256",
        )  # fmt: skip
        response = api.client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401
        assert response.json()["code"] == "invalid_token"

    def test_token_forged_with_another_secret_is_rejected(self, api: Api) -> None:
        user = api.create_user("ana@example.com")
        token = jwt.encode(
            {"sub": str(user.id), "role": "admin", "type": "access",
             "iat": datetime.now(UTC), "exp": datetime.now(UTC) + timedelta(minutes=5)},
            "x" * 40, algorithm="HS256",
        )  # fmt: skip
        response = api.client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401

    def test_alg_none_token_is_rejected(self, api: Api) -> None:
        user = api.create_user("ana@example.com")

        def b64(data: dict[str, object]) -> str:
            return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()

        claims = {
            "sub": str(user.id),
            "role": "admin",
            "type": "access",
            "exp": 9999999999,
            "iat": 1,
        }
        forged = f"{b64({'alg': 'none', 'typ': 'JWT'})}.{b64(claims)}."  # sem assinatura
        response = api.client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {forged}"})
        assert response.status_code == 401

    def test_token_for_a_deleted_user_is_rejected(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        with api.sessions() as session:
            session.execute(text("DELETE FROM users"))
            session.commit()
        assert api.client.get("/api/v1/auth/me", headers=headers).status_code == 401

    def test_deactivating_a_user_invalidates_their_token_immediately(self, api: Api) -> None:
        """Não espera os 15 minutos do JWT: o usuário é relido do banco a cada requisição."""
        headers = api.headers_for("ana@example.com")
        assert api.client.get("/api/v1/auth/me", headers=headers).status_code == 200
        with api.sessions() as session:
            session.execute(text("UPDATE users SET is_active = false"))
            session.commit()
        assert api.client.get("/api/v1/auth/me", headers=headers).status_code == 401

    def test_demoting_an_admin_takes_effect_without_waiting_for_the_token_to_expire(
        self, api: Api
    ) -> None:
        """O papel vem do banco, não do token: um JWT antigo de admin não preserva privilégio."""
        admin = api.headers_for("admin@example.com", UserRole.ADMIN)
        assert api.client.get("/api/v1/users", headers=admin).status_code == 200
        with api.sessions() as session:
            session.execute(text("UPDATE users SET role = 'user'"))
            session.commit()
        assert api.client.get("/api/v1/users", headers=admin).status_code == 403


class TestRefreshRotation:
    def _login_and_get_cookie(self, api: Api) -> str:
        api.create_user("ana@example.com")
        response = api.login("ana@example.com")
        return _cookie_attributes(response)["value"]

    def test_refresh_issues_a_new_access_token_and_rotates_the_cookie(self, api: Api) -> None:
        first = self._login_and_get_cookie(api)
        response = api.client.post("/api/v1/auth/refresh")
        assert response.status_code == 200
        assert response.json()["access_token"]
        second = _cookie_attributes(response)["value"]
        assert second != first

    def test_refresh_tokens_are_stored_only_as_hashes(self, api: Api) -> None:
        raw = self._login_and_get_cookie(api)
        with api.sessions() as session:
            stored = session.execute(text("SELECT token_hash FROM refresh_tokens")).scalar_one()
        assert stored == hash_token(raw)
        assert raw not in stored

    def test_reusing_a_rotated_token_revokes_the_whole_family(self, api: Api) -> None:
        """Roubo detectado: o token antigo reaparece, então a sessão legítima também cai."""
        old = self._login_and_get_cookie(api)
        rotated = api.client.post("/api/v1/auth/refresh")  # legítimo: o antigo fica revogado
        newest = _cookie_attributes(rotated)["value"]

        api.client.cookies.clear()
        api.client.cookies.set("refresh_token", old, path="/api/v1/auth")
        attack = api.client.post("/api/v1/auth/refresh")
        assert attack.status_code == 401

        api.client.cookies.clear()
        api.client.cookies.set("refresh_token", newest, path="/api/v1/auth")
        legit = api.client.post("/api/v1/auth/refresh")
        assert legit.status_code == 401, "o token mais novo precisava ter sido revogado junto"

    def test_two_simultaneous_refreshes_with_one_token_never_both_succeed(self, api: Api) -> None:
        """Rotação atômica: o mesmo token não pode gerar duas sessões novas, nem em corrida."""
        raw = self._login_and_get_cookie(api)
        api.client.cookies.clear()
        barrier = threading.Barrier(2)

        def refresh(_: int) -> int:
            barrier.wait()
            response = api.client.post(
                "/api/v1/auth/refresh", headers={"Cookie": f"refresh_token={raw}"}
            )
            return response.status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            codes = sorted(pool.map(refresh, range(2)))

        assert codes == [200, 401]
        with api.sessions() as session:
            active = session.execute(
                text("SELECT count(*) FROM refresh_tokens WHERE revoked_at IS NULL")
            ).scalar_one()
        assert active == 0, "reuso detectado: a família inteira, inclusive o token novo, cai"

    def test_missing_or_garbage_cookie_is_401(self, api: Api) -> None:
        assert api.client.post("/api/v1/auth/refresh").status_code == 401
        api.client.cookies.set("refresh_token", "lixo", path="/api/v1/auth")
        assert api.client.post("/api/v1/auth/refresh").status_code == 401

    def test_expired_refresh_token_is_rejected(self, api: Api) -> None:
        self._login_and_get_cookie(api)
        with api.sessions() as session:
            session.execute(
                text("UPDATE refresh_tokens SET expires_at = now() - interval '1 minute'")
            )
            session.commit()
        response = api.client.post("/api/v1/auth/refresh")
        assert response.status_code == 401
        assert response.json()["code"] == "refresh_token_expired"

    def test_refresh_fails_after_the_user_is_deactivated(self, api: Api) -> None:
        self._login_and_get_cookie(api)
        with api.sessions() as session:
            session.execute(text("UPDATE users SET is_active = false"))
            session.commit()
        assert api.client.post("/api/v1/auth/refresh").status_code == 401

    def test_logout_revokes_the_session_and_clears_the_cookie(self, api: Api) -> None:
        self._login_and_get_cookie(api)
        response = api.client.post("/api/v1/auth/logout")
        assert response.status_code == 204
        assert "refresh_token=" in response.headers["set-cookie"]
        assert "Max-Age=0" in response.headers["set-cookie"]
        api.client.cookies.set("refresh_token", "reaproveitado", path="/api/v1/auth")
        assert api.client.post("/api/v1/auth/refresh").status_code == 401

    def test_logout_without_a_session_is_idempotent(self, api: Api) -> None:
        assert api.client.post("/api/v1/auth/logout").status_code == 204

    def test_the_refresh_cookie_is_not_accepted_as_a_bearer_credential(self, api: Api) -> None:
        raw = self._login_and_get_cookie(api)
        response = api.client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {raw}"})
        assert response.status_code == 401


class TestLoginRateLimit:
    def test_brute_force_on_one_account_is_throttled(self, make_api) -> None:  # type: ignore[no-untyped-def]
        api = make_api(rate_limit_enabled=True, rate_limit_login_per_minute=5)
        api.create_user("ana@example.com")
        statuses = [
            api.login("ana@example.com", f"tentativa-{i}-xxxxxx").status_code for i in range(8)
        ]
        assert statuses[:5] == [401] * 5
        assert statuses[5:] == [429] * 3
        blocked = api.login("ana@example.com", "outra-tentativa-xx")
        assert int(blocked.headers["retry-after"]) >= 1
        # Mesmo a senha CERTA fica bloqueada durante a janela: é o que impede a força bruta.
        assert api.login("ana@example.com").status_code == 429

    def test_throttling_one_account_does_not_lock_out_others(self, make_api) -> None:  # type: ignore[no-untyped-def]
        api = make_api(rate_limit_enabled=True, rate_limit_login_per_minute=3)
        api.create_user("ana@example.com")
        api.create_user("bia@example.com")
        for i in range(5):
            api.login("ana@example.com", f"tentativa-{i}-xxxxxx")
        assert api.login("bia@example.com").status_code == 200


def test_login_audit_trail_never_contains_the_password(
    api: Api, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    api.create_user("ana@example.com")
    api.login("ana@example.com", "senha-errada-secreta-999")
    api.login("ana@example.com")
    # O caplog vê o evento antes de renderizar: cobre qualquer campo, não só o JSON final.
    logged = caplog.text
    assert "login_failed" in logged
    assert "login_succeeded" in logged
    assert "senha-errada-secreta-999" not in logged
    assert PASSWORD not in logged
