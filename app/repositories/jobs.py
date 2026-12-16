import uuid
from datetime import UTC, datetime
from typing import Any, cast

from sqlalchemy import CursorResult, func, select, update
from sqlalchemy.orm import Session

from app.domain.jobs import JobStatus, sources_allowing
from app.models import Document, Job


def create(
    session: Session, *, document_id: uuid.UUID, owner_id: uuid.UUID, request_id: str | None
) -> Job:
    job = Job(
        document_id=document_id,
        owner_id=owner_id,
        status=JobStatus.QUEUED,
        attempts=0,
        request_id=request_id,
    )
    session.add(job)
    session.flush()
    return job


def get(session: Session, job_id: uuid.UUID, owner_id: uuid.UUID | None = None) -> Job | None:
    stmt = select(Job).where(Job.id == job_id)
    if owner_id is not None:
        stmt = stmt.where(Job.owner_id == owner_id)
    return session.scalar(stmt)


def latest_for_document(session: Session, document_id: uuid.UUID) -> Job | None:
    return session.scalar(
        select(Job)
        .where(Job.document_id == document_id)
        .order_by(Job.created_at.desc(), Job.id.desc())
        .limit(1)
    )


def list_page(
    session: Session,
    *,
    owner_id: uuid.UUID | None,
    status: JobStatus | None,
    document_id: uuid.UUID | None,
    limit: int,
    offset: int,
) -> tuple[list[Job], int]:
    conditions = []
    if owner_id is not None:
        conditions.append(Job.owner_id == owner_id)
    if status is not None:
        conditions.append(Job.status == status)
    if document_id is not None:
        conditions.append(Job.document_id == document_id)
    total = session.scalar(select(func.count()).select_from(Job).where(*conditions)) or 0
    rows = session.scalars(
        select(Job)
        .where(*conditions)
        .order_by(Job.created_at.desc(), Job.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(rows), total


def _mirror_to_document(session: Session, job: Job) -> None:
    session.execute(
        update(Document).where(Document.id == job.document_id).values(status=job.status)
    )


def transition(
    session: Session,
    job_id: uuid.UUID,
    target: JobStatus,
    *,
    from_states: frozenset[JobStatus] | None = None,
    **fields: Any,
) -> Job | None:
    """Transição atômica: o UPDATE só acontece se o estado atual permitir.

    Devolve o job atualizado, ou None se o estado atual não permitia (por exemplo, o usuário
    cancelou enquanto o worker terminava). Dois atores concorrentes nunca "ganham" os dois.
    """
    sources = from_states if from_states is not None else sources_allowing(target)
    job = session.scalar(
        update(Job)
        .where(Job.id == job_id, Job.status.in_(sources))
        .values(status=target, **fields)
        .returning(Job)
        .execution_options(populate_existing=True)
    )
    if job is not None:
        _mirror_to_document(session, job)
    return job


def start(session: Session, job_id: uuid.UUID, *, redelivered: bool) -> Job | None:
    """queued -> running. Numa reentrega (worker morreu no meio), retoma um job já `running`."""
    now = datetime.now(UTC)
    job = transition(
        session,
        job_id,
        JobStatus.RUNNING,
        from_states=frozenset({JobStatus.QUEUED}),
        started_at=now,
        attempts=Job.attempts + 1,
    )
    if job is None and redelivered:
        job = session.scalar(
            update(Job)
            .where(Job.id == job_id, Job.status == JobStatus.RUNNING)
            .values(attempts=Job.attempts + 1)
            .returning(Job)
            .execution_options(populate_existing=True)
        )
    return job


def report_progress(session: Session, job_id: uuid.UUID, details: dict[str, Any]) -> bool:
    """Grava o andamento só se o job ainda está em execução.

    False significa que ele deixou de estar (cancelado, apagado): quem processa deve parar.
    Um job cancelado nunca é "ressuscitado" por uma escrita de progresso atrasada.
    """
    outcome = session.execute(
        update(Job).where(Job.id == job_id, Job.status == JobStatus.RUNNING).values(details=details)
    )
    return cast("CursorResult[Any]", outcome).rowcount == 1


def is_running(session: Session, job_id: uuid.UUID) -> bool:
    return session.scalar(select(Job.status).where(Job.id == job_id)) == JobStatus.RUNNING
