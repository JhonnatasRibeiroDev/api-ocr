import uuid
from dataclasses import dataclass
from typing import Literal

from app.domain.users import API_KEY_SCOPES, Scope, UserRole

# O que uma pessoa autenticada por login pode fazer.
_USER_SCOPES = frozenset(
    {Scope.DOCUMENTS_READ, Scope.DOCUMENTS_WRITE, Scope.JOBS_READ, Scope.API_KEYS_MANAGE}
)


@dataclass(frozen=True)
class Principal:
    """Quem está fazendo a requisição, já autenticado."""

    user_id: uuid.UUID
    role: UserRole
    scopes: frozenset[Scope]
    method: Literal["jwt", "api_key"]
    api_key_id: uuid.UUID | None = None

    def has_scope(self, scope: Scope) -> bool:
        return scope in self.scopes

    @property
    def rate_limit_id(self) -> str:
        """Identidade para o rate limit: cada chave tem a própria cota."""
        return f"key:{self.api_key_id}" if self.api_key_id else f"user:{self.user_id}"

    @property
    def sees_all_owners(self) -> bool:
        return Scope.ADMIN in self.scopes

    @property
    def owner_filter(self) -> uuid.UUID | None:
        """None = sem filtro de dono (administrador)."""
        return None if self.sees_all_owners else self.user_id


def principal_for_user(user_id: uuid.UUID, role: UserRole) -> Principal:
    scopes = set(_USER_SCOPES)
    if role is UserRole.ADMIN:
        scopes.add(Scope.ADMIN)
    return Principal(user_id=user_id, role=role, scopes=frozenset(scopes), method="jwt")


def principal_for_api_key(
    user_id: uuid.UUID, role: UserRole, scopes: list[str], api_key_id: uuid.UUID
) -> Principal:
    # Só escopos conhecidos e permitidos para chaves; o resto é ignorado. Chave nunca é admin.
    granted = frozenset(Scope(s) for s in scopes if s in {x.value for x in API_KEY_SCOPES})
    return Principal(
        user_id=user_id, role=role, scopes=granted, method="api_key", api_key_id=api_key_id
    )
