"""Ingestão e ciclo de vida de documentos."""

import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from celery import Celery
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.config import ApiSettings
from app.core.errors import (
    Conflict,
    NotFound,
    ServiceUnavailable,
    Unprocessable,
    UnsupportedMediaType,
)
from app.core.logging import get_logger
from app.domain.jobs import CANCELLABLE_STATUSES, JobStatus
from app.models import Document, Job
from app.repositories import documents, idempotency, jobs
from app.schemas.documents import ProcessingOptions
from app.security.inspection import inspect_file
from app.security.principal import Principal
from app.security.uploads import (
    KINDS,
    SNIFF_BYTES,
    detect_kind,
    parse_page_spec,
    sanitize_filename,
    validate_declared_type,
)
from app.storage.base import StagedObject, Storage, StorageError

logger = get_logger(__name__)

PROCESS_TASK = "documents.process"
MAX_IDEMPOTENCY_KEY_LENGTH = 255


@dataclass(frozen=True)
class IngestOutcome:
    document: Document
    job: Job
    duplicate: bool = False
    replayed: bool = False


def _validate_idempotency_key(key: str) -> str:
    if (
        not key
        or len(key) > MAX_IDEMPOTENCY_KEY_LENGTH
        or not key.isascii()
        or not key.isprintable()
    ):
        raise Unprocessable("Idempotency-Key inválida.", code="invalid_idempotency_key")
    return key


def _fingerprint(staged: StagedObject, options: ProcessingOptions, filename: str) -> str:
    material = f"{staged.sha256}|{options.model_dump_json()}|{filename}"
    return hashlib.sha256(material.encode()).hexdigest()


def _existing_outcome(session: Session, document: Document, **flags: bool) -> IngestOutcome:
    job = jobs.latest_for_document(session, document.id)
    if job is None:  # não deveria ocorrer: todo documento nasce com um job
        raise Conflict("Documento sem job associado.", code="inconsistent_state")
    return IngestOutcome(document=document, job=job, **flags)


def ingest(
    *,
    session: Session,
    storage: Storage,
    celery: Celery,
    settings: ApiSettings,
    principal: Principal,
    staged: StagedObject,
    filename: str | None,
    content_type: str | None,
    options: ProcessingOptions,
    idempotency_key: str | None,
    request_id: str | None,
) -> IngestOutcome:
    safe_name = sanitize_filename(filename)

    # 1. O conteúdo manda: tipo pela assinatura, e o que o cliente declarou precisa concordar.
    with Path(staged.path).open("rb") as handle:
        kind = detect_kind(handle.read(SNIFF_BYTES))
    if kind is None:
        raise UnsupportedMediaType(
            "Tipo de arquivo não suportado. Envie PDF, PNG, JPEG ou TIFF.",
            code="unsupported_file_type",
        )
    validate_declared_type(kind, content_type, filename)

    # 2. Idempotência: o mesmo pedido repetido devolve o resultado original.
    fingerprint = _fingerprint(staged, options, safe_name)
    if idempotency_key is not None:
        key = _validate_idempotency_key(idempotency_key)
        record = idempotency.get_valid(
            session, principal.user_id, key, timedelta(hours=settings.idempotency_ttl_hours)
        )
        if record is not None:
            if record.fingerprint != fingerprint:
                raise Unprocessable(
                    "Esta Idempotency-Key já foi usada com um pedido diferente.",
                    code="idempotency_key_reused",
                )
            document = documents.get(session, record.document_id, principal.user_id)
            if document is not None:
                return _existing_outcome(session, document, replayed=True)

    # 3. Deduplicação por conteúdo. Vem antes da inspeção: o arquivo já foi validado antes.
    existing = documents.get_by_hash(session, principal.user_id, staged.sha256)
    if existing is not None:
        return _existing_outcome(session, existing, duplicate=True)

    # 4. Inspeção em subprocesso isolado (páginas, dimensões, criptografia, integridade).
    inspection = inspect_file(staged.path, kind, settings, options.dpi)
    if options.pages:
        parse_page_spec(options.pages, inspection.pages)

    # 5. Publica o arquivo e registra documento + job numa transação.
    document_id = uuid.uuid4()
    storage_key = f"documents/{document_id}/original"
    storage.commit(staged, storage_key)
    try:
        document = documents.create(
            session,
            id=document_id,
            owner_id=principal.user_id,
            filename=safe_name,
            kind=kind,
            content_type=KINDS[kind].mime,
            size_bytes=staged.size,
            sha256=staged.sha256,
            storage_key=storage_key,
            page_count=inspection.pages,
            options=options.model_dump(mode="json"),
            status=JobStatus.QUEUED,
        )
        job = jobs.create(
            session, document_id=document.id, owner_id=principal.user_id, request_id=request_id
        )
        if idempotency_key is not None:
            idempotency.create(
                session,
                owner_id=principal.user_id,
                key=idempotency_key,
                fingerprint=fingerprint,
                document_id=document.id,
                job_id=job.id,
            )
        session.commit()
    except IntegrityError:
        # Corrida: outro pedido idêntico venceu entre a checagem e a gravação.
        session.rollback()
        _delete_object(storage, storage_key)
        winner = documents.get_by_hash(session, principal.user_id, staged.sha256)
        if winner is None:
            raise
        return _existing_outcome(session, winner, duplicate=True)
    except Exception:
        session.rollback()
        _delete_object(storage, storage_key)
        raise

    # 6. Enfileira só depois do commit, senão o worker poderia procurar um job que ainda não existe.
    try:
        celery.send_task(
            PROCESS_TASK, args=[str(job.id)], task_id=str(job.id), queue=settings.celery_queue
        )
    except Exception:
        logger.error("enqueue_failed", job_id=str(job.id), exc_info=True)
        documents.delete_by_id(session, document.id)
        session.commit()
        _delete_object(storage, storage_key)
        raise ServiceUnavailable(
            "A fila de processamento está indisponível. Tente novamente em instantes.",
            code="queue_unavailable",
            headers={"Retry-After": "5"},
        ) from None

    audit(
        "document_uploaded",
        actor_id=principal.user_id,
        document_id=str(document.id),
        job_id=str(job.id),
        sha256=document.sha256,
        size_bytes=document.size_bytes,
        auth_method=principal.method,
    )
    return IngestOutcome(document=document, job=job)


def _delete_object(storage: Storage, key: str) -> None:
    try:
        storage.delete(key)
    except StorageError:
        logger.error("storage_cleanup_failed", storage_key=key, exc_info=True)


def get_document(session: Session, principal: Principal, document_id: uuid.UUID) -> Document:
    document = documents.get(session, document_id, principal.owner_filter)
    if document is None:
        # 404, e não 403, para não revelar que o id existe para outro usuário (BOLA).
        raise NotFound("Documento não encontrado.", code="document_not_found")
    return document


def delete_document(
    session: Session, storage: Storage, principal: Principal, document_id: uuid.UUID
) -> None:
    document = get_document(session, principal, document_id)
    storage_key = document.storage_key
    documents.delete_by_id(session, document.id)  # jobs e idempotência saem em cascata
    session.commit()
    _delete_object(storage, storage_key)
    audit("document_deleted", actor_id=principal.user_id, document_id=str(document_id))


def cancel_document(session: Session, principal: Principal, document_id: uuid.UUID) -> Job:
    document = get_document(session, principal, document_id)
    job = jobs.latest_for_document(session, document.id)
    if job is None or job.status not in CANCELLABLE_STATUSES:
        raise Conflict(
            "O processamento não está em andamento, então não pode ser cancelado.",
            code="job_not_cancellable",
        )
    cancelled = jobs.transition(
        session,
        job.id,
        JobStatus.CANCELLED,
        from_states=CANCELLABLE_STATUSES,
        finished_at=datetime.now(UTC),
    )
    session.commit()
    if cancelled is None:  # o worker terminou no meio do caminho
        raise Conflict(
            "O processamento terminou antes do cancelamento.", code="job_not_cancellable"
        )
    audit(
        "job_cancelled",
        actor_id=principal.user_id,
        document_id=str(document_id),
        job_id=str(job.id),
    )
    return cancelled


def get_job(session: Session, principal: Principal, job_id: uuid.UUID) -> Job:
    job = jobs.get(session, job_id, principal.owner_filter)
    if job is None:
        raise NotFound("Job não encontrado.", code="job_not_found")
    return job
