import time
import uuid

import pytest

from app.domain.users import API_KEY_SCOPES, Scope, UserRole
from app.schemas.api_keys import ApiKeyCreate
from app.security.passwords import burn_password_time, hash_password, verify_password
from app.security.principal import principal_for_api_key, principal_for_user


class TestPasswords:
    def test_hash_is_argon2id_and_never_contains_the_password(self) -> None:
        hashed = hash_password("uma-senha-bem-longa")
        assert hashed.startswith("$argon2id$")
        assert "uma-senha-bem-longa" not in hashed

    def test_same_password_hashes_differently_each_time(self) -> None:
        assert hash_password("mesma-senha-123") != hash_password("mesma-senha-123")

    def test_verify(self) -> None:
        hashed = hash_password("correta-horse-battery")
        assert verify_password("correta-horse-battery", hashed)
        assert not verify_password("errada-horse-battery", hashed)

    def test_unknown_user_path_costs_about_the_same_as_a_real_verification(self) -> None:
        """Sem isso, a resposta rápida revelaria quais e-mails existem (enumeração por tempo)."""
        hashed = hash_password("senha-real-do-usuario")
        burn_password_time("aquecimento")  # gera o hash descartável (custo único)
        verify_password("aquecimento", hashed)

        def best_of(runs: int, fn: object) -> float:
            samples = []
            for _ in range(runs):
                started = time.perf_counter()
                fn()  # type: ignore[operator]
                samples.append(time.perf_counter() - started)
            return min(samples)

        real = best_of(5, lambda: verify_password("senha-errada", hashed))
        fake = best_of(5, lambda: burn_password_time("senha-errada"))
        assert fake > real * 0.5, (
            f"o caminho de usuário inexistente é rápido demais ({fake} vs {real})"
        )


class TestPrincipal:
    def test_regular_user_scopes(self) -> None:
        principal = principal_for_user(uuid.uuid4(), UserRole.USER)
        assert principal.has_scope(Scope.DOCUMENTS_WRITE)
        assert principal.has_scope(Scope.API_KEYS_MANAGE)
        assert not principal.has_scope(Scope.ADMIN)
        assert principal.owner_filter == principal.user_id

    def test_admin_sees_all_owners(self) -> None:
        principal = principal_for_user(uuid.uuid4(), UserRole.ADMIN)
        assert principal.has_scope(Scope.ADMIN)
        assert principal.owner_filter is None

    def test_api_key_never_receives_admin_even_if_stored_scopes_say_so(self) -> None:
        """Defesa em profundidade: mesmo com lixo no banco, uma chave não vira admin."""
        principal = principal_for_api_key(
            uuid.uuid4(),
            UserRole.ADMIN,  # o dono é admin
            ["documents:read", "admin", "api_keys:manage", "inventado"],
            uuid.uuid4(),
        )
        assert principal.scopes == {Scope.DOCUMENTS_READ}
        assert not principal.sees_all_owners
        assert principal.owner_filter == principal.user_id

    def test_api_key_scopes_are_a_strict_subset_of_user_scopes(self) -> None:
        assert Scope.ADMIN not in API_KEY_SCOPES
        assert Scope.API_KEYS_MANAGE not in API_KEY_SCOPES

    def test_each_api_key_has_its_own_rate_limit_identity(self) -> None:
        owner = uuid.uuid4()
        one = principal_for_api_key(owner, UserRole.USER, ["jobs:read"], uuid.uuid4())
        two = principal_for_api_key(owner, UserRole.USER, ["jobs:read"], uuid.uuid4())
        login = principal_for_user(owner, UserRole.USER)
        assert len({one.rate_limit_id, two.rate_limit_id, login.rate_limit_id}) == 3


class TestApiKeyCreateSchema:
    @pytest.mark.parametrize("scope", ["admin", "api_keys:manage"])
    def test_forbidden_scopes_are_rejected_at_creation(self, scope: str) -> None:
        with pytest.raises(ValueError, match="não permitidos"):
            ApiKeyCreate(name="x", scopes=[scope])

    def test_scopes_are_deduplicated_and_sorted(self) -> None:
        body = ApiKeyCreate(name="x", scopes=["jobs:read", "documents:read", "jobs:read"])
        assert [s.value for s in body.scopes] == ["documents:read", "jobs:read"]

    def test_at_least_one_scope(self) -> None:
        with pytest.raises(ValueError, match="at least 1"):
            ApiKeyCreate(name="x", scopes=[])
