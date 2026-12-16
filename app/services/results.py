"""Leitura dos resultados de processamento: decide o que o usuário pode ver e quando."""

import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.errors import Conflict, NotFound
from app.domain.jobs import JobStatus
from app.domain.results import SCHEMA_VERSION, EngineRef, PageResult, PageStatus, PageSummary
from app.models import Document, Job
from app.repositories import jobs, page_results
from app.schemas.results import DocumentResultHeader, PagesOut, ResultSummary
from app.security.principal import Principal
from app.services.documents import get_document

# Estados em que existe resultado a ler. `needs_review` (Fase 7) já tem páginas extraídas.
_READABLE = frozenset({JobStatus.COMPLETED, JobStatus.NEEDS_REVIEW})


@dataclass(frozen=True)
class ReadyResult:
    document: Document
    job: Job


def resolve(session: Session, principal: Principal, document_id: uuid.UUID) -> ReadyResult:
    """O documento (404 se não for do usuário) e o job mais recente, se já tem resultado."""
    document = get_document(session, principal, document_id)
    job = jobs.latest_for_document(session, document.id)
    if job is None or job.status in {JobStatus.QUEUED, JobStatus.RUNNING}:
        raise Conflict(
            "O documento ainda está sendo processado. Consulte /status e tente de novo.",
            code="result_not_ready",
        )
    if job.status is JobStatus.FAILED:
        raise Conflict(
            f"O processamento falhou: {job.error_message or 'erro desconhecido'}",
            code="processing_failed",
        )
    if job.status is JobStatus.CANCELLED:
        raise Conflict("O processamento foi cancelado.", code="processing_cancelled")
    if job.status not in _READABLE:  # defesa: um estado novo não vira "legível" por omissão
        raise Conflict("Resultado indisponível.", code="result_not_ready")
    return ReadyResult(document=document, job=job)


def summarize(items: list[PageSummary]) -> ResultSummary:
    by_status: dict[str, int] = {}
    for item in items:
        by_status[item.status.value] = by_status.get(item.status.value, 0) + 1
    needing_ocr = [i.page for i in items if i.status is PageStatus.NEEDS_OCR]
    failed = [i.page for i in items if i.status is PageStatus.FAILED]
    return ResultSummary(
        pages_selected=len(items),
        pages_by_status=dict(sorted(by_status.items())),
        pages_needing_ocr=needing_ocr,
        pages_failed=failed,
        complete=not needing_ocr and not failed,
    )


def _engines(items: list[PageSummary]) -> list[EngineRef]:
    seen: dict[tuple[str, str], EngineRef] = {}
    for item in items:
        for engine in item.engines:
            seen.setdefault((engine.name, engine.version), engine)
    return list(seen.values())


def _require_pages(items: list[PageSummary]) -> None:
    if not items:
        # Concluído sem páginas gravadas: processado antes de a extração existir.
        raise Conflict(
            "Este documento não tem resultado de extração. Envie-o novamente.",
            code="result_unavailable",
        )


def build_header(session: Session, ready: ReadyResult) -> DocumentResultHeader:
    items = page_results.list_summaries(session, ready.job.id)
    _require_pages(items)
    return DocumentResultHeader(
        schema_version=SCHEMA_VERSION,
        document_id=ready.document.id,
        job_id=ready.job.id,
        filename=ready.document.filename,
        kind=ready.document.kind,
        page_count=ready.document.page_count,
        engines=_engines(items),
        summary=summarize(items),
    )


def list_pages(session: Session, ready: ReadyResult) -> PagesOut:
    items = page_results.list_summaries(session, ready.job.id)
    _require_pages(items)
    return PagesOut(
        document_id=ready.document.id,
        job_id=ready.job.id,
        schema_version=SCHEMA_VERSION,
        page_count=ready.document.page_count,
        summary=summarize(items),
        items=items,
    )


def get_page(session: Session, ready: ReadyResult, page: int) -> PageResult:
    if page > ready.document.page_count:
        raise NotFound(
            f"O documento tem {ready.document.page_count} páginas.", code="page_not_found"
        )
    result = page_results.get(session, ready.job.id, page)
    if result is None:
        raise NotFound(
            "Esta página não foi processada (fora da seleção de páginas do envio).",
            code="page_not_processed",
        )
    return result
