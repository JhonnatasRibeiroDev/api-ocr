import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ColumnElement, delete, func, select
from sqlalchemy.orm import Session

from app.domain.jobs import JobStatus
from app.models import Document

# Lista branca: o parâmetro `sort` nunca chega ao SQL como texto.
_SORTS: dict[str, tuple[Any, ...]] = {
    "created_at": (Document.created_at.asc(), Document.id.asc()),
    "-created_at": (Document.created_at.desc(), Document.id.desc()),
    "filename": (func.lower(Document.filename).asc(), Document.id.asc()),
    "-filename": (func.lower(Document.filename).desc(), Document.id.desc()),
    "size_bytes": (Document.size_bytes.asc(), Document.id.asc()),
    "-size_bytes": (Document.size_bytes.desc(), Document.id.desc()),
}


def escape_like(text: str) -> str:
    """Neutraliza curingas do LIKE para que a busca seja por texto literal."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def create(session: Session, **fields: Any) -> Document:
    document = Document(**fields)
    session.add(document)
    session.flush()
    return document


def get(session: Session, document_id: uuid.UUID, owner_id: uuid.UUID | None) -> Document | None:
    """`owner_id=None` significa administrador (sem filtro de dono)."""
    stmt = select(Document).where(Document.id == document_id)
    if owner_id is not None:
        stmt = stmt.where(Document.owner_id == owner_id)
    return session.scalar(stmt)


def get_by_hash(session: Session, owner_id: uuid.UUID, sha256: str) -> Document | None:
    return session.scalar(
        select(Document).where(Document.owner_id == owner_id, Document.sha256 == sha256)
    )


def _filters(
    owner_id: uuid.UUID | None,
    status: JobStatus | None,
    q: str | None,
    created_from: datetime | None,
    created_to: datetime | None,
    sha256: str | None,
) -> list[ColumnElement[bool]]:
    conditions: list[ColumnElement[bool]] = []
    if owner_id is not None:
        conditions.append(Document.owner_id == owner_id)
    if status is not None:
        conditions.append(Document.status == status)
    if q:
        conditions.append(Document.filename.ilike(f"%{escape_like(q)}%", escape="\\"))
    if created_from is not None:
        conditions.append(Document.created_at >= created_from)
    if created_to is not None:
        conditions.append(Document.created_at <= created_to)
    if sha256:
        conditions.append(Document.sha256 == sha256.lower())
    return conditions


def list_page(
    session: Session,
    *,
    owner_id: uuid.UUID | None,
    status: JobStatus | None,
    q: str | None,
    created_from: datetime | None,
    created_to: datetime | None,
    sha256: str | None,
    sort: str,
    limit: int,
    offset: int,
) -> tuple[list[Document], int]:
    conditions = _filters(owner_id, status, q, created_from, created_to, sha256)
    total = session.scalar(select(func.count()).select_from(Document).where(*conditions)) or 0
    stmt = select(Document).where(*conditions).order_by(*_SORTS[sort]).limit(limit).offset(offset)
    return list(session.scalars(stmt)), total


def delete_by_id(session: Session, document_id: uuid.UUID) -> None:
    session.execute(delete(Document).where(Document.id == document_id))
