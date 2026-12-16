"""Tokens: JWT de acesso, refresh opaco e API Keys. Ver docs/adr/0006."""

import hashlib
import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt

from app.core.config import ApiSettings
from app.domain.users import UserRole

JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_TYPE = "access"  # noqa: S105  (nome do tipo de token, não um segredo)

API_KEY_PATTERN = re.compile(r"ocr_(?P<prefix>[0-9a-f]{8})_(?P<secret>[A-Za-z0-9_-]{43})")


class TokenError(Exception):
    """Token ausente, malformado, expirado ou com assinatura inválida."""


@dataclass(frozen=True)
class AccessClaims:
    user_id: uuid.UUID
    role: UserRole
    expires_at: datetime


def hash_token(token: str) -> str:
    """SHA-256 em hexadecimal. Basta para segredos com 256 bits de entropia."""
    return hashlib.sha256(token.encode()).hexdigest()


def create_access_token(
    settings: ApiSettings, user_id: uuid.UUID, role: UserRole, now: datetime | None = None
) -> tuple[str, int]:
    """Devolve (token, expires_in_segundos)."""
    issued = now or datetime.now(UTC)
    ttl = timedelta(minutes=settings.access_token_ttl_minutes)
    payload = {
        "sub": str(user_id),
        "role": role.value,
        "type": ACCESS_TOKEN_TYPE,
        "iat": issued,
        "exp": issued + ttl,
        "jti": uuid.uuid4().hex,
    }
    token = jwt.encode(payload, settings.jwt_secret.get_secret_value(), algorithm=JWT_ALGORITHM)
    return token, int(ttl.total_seconds())


def decode_access_token(settings: ApiSettings, token: str) -> AccessClaims:
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=[JWT_ALGORITHM],  # fixo: sem confusão de algoritmo nem "alg: none"
            options={"require": ["exp", "sub", "iat"]},
        )
        if payload.get("type") != ACCESS_TOKEN_TYPE:
            raise TokenError("tipo de token inesperado")
        return AccessClaims(
            user_id=uuid.UUID(payload["sub"]),
            role=UserRole(payload["role"]),
            expires_at=datetime.fromtimestamp(payload["exp"], UTC),
        )
    except (jwt.PyJWTError, ValueError, KeyError) as exc:
        raise TokenError(str(exc)) from exc


def generate_refresh_token() -> str:
    return secrets.token_urlsafe(32)


@dataclass(frozen=True)
class NewApiKey:
    prefix: str
    secret: str  # chave completa; exibida uma única vez
    key_hash: str


def generate_api_key() -> NewApiKey:
    prefix = secrets.token_hex(4)
    full = f"ocr_{prefix}_{secrets.token_urlsafe(32)}"
    return NewApiKey(prefix=prefix, secret=full, key_hash=hash_token(full))


def parse_api_key(value: str) -> tuple[str, str] | None:
    """Devolve (prefixo, hash) se o formato for válido; None caso contrário."""
    match = API_KEY_PATTERN.fullmatch(value)
    if match is None:
        return None
    return match["prefix"], hash_token(value)
