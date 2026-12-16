import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import IdempotencyKey


def get_valid(
    session: Session, owner_id: uuid.UUID, key: str, ttl: timedelta
) -> IdempotencyKey | None:
    """Devolve o registro se ainda estiver dentro da validade; registros vencidos são removidos."""
    record = session.scalar(
        select(IdempotencyKey).where(IdempotencyKey.owner_id == owner_id, IdempotencyKey.key == key)
    )
    if record is None:
        return None
    if datetime.now(UTC) - record.created_at > ttl:
        session.execute(delete(IdempotencyKey).where(IdempotencyKey.id == record.id))
        session.flush()
        return None
    return record


def create(
    session: Session,
    *,
    owner_id: uuid.UUID,
    key: str,
    fingerprint: str,
    document_id: uuid.UUID,
    job_id: uuid.UUID,
) -> IdempotencyKey:
    record = IdempotencyKey(
        owner_id=owner_id, key=key, fingerprint=fingerprint, document_id=document_id, job_id=job_id
    )
    session.add(record)
    session.flush()
    return record
