"""Gestão de usuários e API Keys."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.errors import Conflict, NotFound
from app.domain.users import UserRole
from app.models import ApiKey, User
from app.repositories import api_keys, refresh_tokens, users
from app.schemas.api_keys import ApiKeyCreate
from app.security.passwords import hash_password
from app.security.principal import Principal
from app.security.tokens import generate_api_key


def create_user(
    session: Session, *, email: str, password: str, role: UserRole, actor_id: uuid.UUID | None
) -> User:
    normalized = email.strip().lower()
    if users.get_by_email(session, normalized) is not None:
        raise Conflict("Já existe um usuário com este e-mail.", code="email_already_exists")
    try:
        user = users.create(
            session, email=normalized, password_hash=hash_password(password), role=role
        )
        session.commit()
    except IntegrityError:  # corrida entre dois cadastros do mesmo e-mail
        session.rollback()
        raise Conflict(
            "Já existe um usuário com este e-mail.", code="email_already_exists"
        ) from None
    audit("user_created", actor_id=actor_id, target_id=str(user.id), role=role.value)
    return user


def update_user(
    session: Session,
    *,
    target_id: uuid.UUID,
    actor: Principal,
    is_active: bool | None,
    role: UserRole | None,
) -> User:
    user = users.get(session, target_id)
    if user is None:
        raise NotFound("Usuário não encontrado.", code="user_not_found")
    if target_id == actor.user_id and (is_active is False or (role and role != user.role)):
        # Evita o administrador trancar o próprio acesso por engano.
        raise Conflict(
            "Você não pode desativar nem rebaixar a própria conta.", code="cannot_modify_self"
        )
    if is_active is not None:
        user.is_active = is_active
        if not is_active:
            refresh_tokens.revoke_all_for_user(session, user.id)
    if role is not None:
        user.role = role
    session.commit()
    audit(
        "user_updated",
        actor_id=actor.user_id,
        target_id=str(user.id),
        is_active=user.is_active,
        role=user.role.value,
    )
    return user


def create_api_key(
    session: Session, principal: Principal, body: ApiKeyCreate
) -> tuple[ApiKey, str]:
    new = generate_api_key()
    expires_at = (
        datetime.now(UTC) + timedelta(days=body.expires_in_days) if body.expires_in_days else None
    )
    key = api_keys.create(
        session,
        owner_id=principal.user_id,
        name=body.name,
        prefix=new.prefix,
        key_hash=new.key_hash,
        scopes=[s.value for s in body.scopes],
        expires_at=expires_at,
    )
    session.commit()
    audit("api_key_created", actor_id=principal.user_id, key_id=str(key.id), prefix=key.prefix)
    return key, new.secret


def revoke_api_key(session: Session, principal: Principal, key_id: uuid.UUID) -> None:
    key = api_keys.get_for_owner(session, key_id, principal.user_id)
    if key is None:
        raise NotFound("API Key não encontrada.", code="api_key_not_found")
    if key.revoked_at is None:
        key.revoked_at = datetime.now(UTC)
        session.commit()
        audit("api_key_revoked", actor_id=principal.user_id, key_id=str(key.id), prefix=key.prefix)
