"""Login, sessão (refresh rotativo) e resolução de credenciais. Ver docs/adr/0006."""

import hmac
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.config import ApiSettings
from app.core.errors import Unauthorized
from app.models import User
from app.repositories import api_keys, refresh_tokens, users
from app.security.passwords import burn_password_time, verify_password
from app.security.principal import Principal, principal_for_api_key, principal_for_user
from app.security.tokens import (
    TokenError,
    create_access_token,
    decode_access_token,
    generate_refresh_token,
    hash_token,
    parse_api_key,
)

INVALID_CREDENTIALS = "E-mail ou senha inválidos."


def authenticate(session: Session, email: str, password: str) -> User:
    user = users.get_by_email(session, email.lower())
    if user is None:
        burn_password_time(password)  # mesmo custo de uma senha errada: sem enumeração por tempo
        audit("login_failed", reason="unknown_user")
        raise Unauthorized(INVALID_CREDENTIALS, code="invalid_credentials")
    if not verify_password(password, user.password_hash) or not user.is_active:
        audit("login_failed", actor_id=user.id, reason="bad_password_or_inactive")
        raise Unauthorized(INVALID_CREDENTIALS, code="invalid_credentials")
    audit("login_succeeded", actor_id=user.id)
    return user


def start_session(
    session: Session, settings: ApiSettings, user: User, family_id: uuid.UUID | None = None
) -> tuple[str, int, str]:
    """Emite (access_token, expires_in, refresh_token). O refresh só existe em claro aqui."""
    access, expires_in = create_access_token(settings, user.id, user.role)
    refresh = generate_refresh_token()
    refresh_tokens.create(
        session,
        user_id=user.id,
        family_id=family_id or uuid.uuid4(),
        token_hash=hash_token(refresh),
        expires_at=datetime.now(UTC) + timedelta(days=settings.refresh_token_ttl_days),
    )
    session.commit()
    return access, expires_in, refresh


def rotate_session(
    session: Session, settings: ApiSettings, raw_refresh: str
) -> tuple[User, str, int, str]:
    """Troca um refresh válido por um par novo. Reusar um token revogado derruba a família."""
    record = refresh_tokens.get_by_hash(session, hash_token(raw_refresh))
    if record is None:
        raise Unauthorized("Sessão inválida.", code="invalid_refresh_token")

    if record.revoked_at is not None:
        # Um token já usado voltou: quem o apresenta pode ser o ladrão ou a vítima. Sem como saber,
        # então a família toda é revogada e o login é exigido de novo.
        refresh_tokens.revoke_family(session, record.family_id)
        session.commit()
        audit(
            "refresh_token_reuse_detected", actor_id=record.user_id, family_id=str(record.family_id)
        )
        raise Unauthorized("Sessão inválida.", code="invalid_refresh_token")

    if record.expires_at <= datetime.now(UTC):
        raise Unauthorized("Sessão expirada.", code="refresh_token_expired")

    user = users.get(session, record.user_id)
    if user is None or not user.is_active:
        raise Unauthorized("Sessão inválida.", code="invalid_refresh_token")

    if not refresh_tokens.revoke_if_active(session, record.id):
        # Dois pedidos usaram o mesmo token ao mesmo tempo: tratado como reuso.
        refresh_tokens.revoke_family(session, record.family_id)
        session.commit()
        audit(
            "refresh_token_reuse_detected", actor_id=record.user_id, family_id=str(record.family_id)
        )
        raise Unauthorized("Sessão inválida.", code="invalid_refresh_token")

    access, expires_in, refresh = start_session(session, settings, user, family_id=record.family_id)
    return user, access, expires_in, refresh


def end_session(session: Session, raw_refresh: str | None) -> None:
    if not raw_refresh:
        return
    record = refresh_tokens.get_by_hash(session, hash_token(raw_refresh))
    if record is not None:
        refresh_tokens.revoke_family(session, record.family_id)
        session.commit()
        audit("logout", actor_id=record.user_id)


def principal_from_bearer(session: Session, settings: ApiSettings, token: str) -> Principal:
    try:
        claims = decode_access_token(settings, token)
    except TokenError:
        raise Unauthorized("Token inválido ou expirado.", code="invalid_token") from None
    # O usuário é relido a cada requisição: desativar uma conta vale imediatamente, e o papel
    # vem do banco, não do token (rebaixar um admin não espera o token vencer).
    user = users.get(session, claims.user_id)
    if user is None or not user.is_active:
        raise Unauthorized("Token inválido ou expirado.", code="invalid_token")
    return principal_for_user(user.id, user.role)


def principal_from_api_key(session: Session, raw_key: str) -> Principal:
    parsed = parse_api_key(raw_key)
    invalid = Unauthorized("API Key inválida.", code="invalid_api_key")
    if parsed is None:
        raise invalid
    prefix, presented_hash = parsed
    key = api_keys.get_by_prefix(session, prefix)
    # Comparação em tempo constante do hash.
    if key is None or not hmac.compare_digest(key.key_hash, presented_hash):
        raise invalid
    now = datetime.now(UTC)
    if key.revoked_at is not None or (key.expires_at is not None and key.expires_at <= now):
        raise invalid
    owner = users.get(session, key.owner_id)
    if owner is None or not owner.is_active:
        raise invalid
    api_keys.touch_last_used(session, key)
    session.commit()
    return principal_for_api_key(owner.id, owner.role, key.scopes, key.id)
