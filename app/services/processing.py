"""Execução de um job do pipeline: o que a tarefa Celery faz, sem depender do Celery.

Separado da tarefa para ser exercitado com infraestrutura real em processo (testes) e pelo worker
com a mesma lógica.
"""

import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.logging import bind_context, get_logger
from app.domain.jobs import JobStatus
from app.models import Document
from app.pipeline.extraction.runner import EXTRACTOR_SCRIPT
from app.repositories import jobs, page_results
from app.services.extraction import ExtractionError, run_extraction
from app.services.integrity import IntegrityCheckError, verify_original
from app.storage.base import Storage

logger = get_logger(__name__)


def run_job(
    factory: sessionmaker[Session],
    storage: Storage,
    settings: Settings,
    job_id: uuid.UUID,
    *,
    redelivered: bool = False,
    extractor_script: Path = EXTRACTOR_SCRIPT,
) -> dict[str, Any]:
    """Confere a integridade do original e extrai o texto nativo por página.

    Páginas que só OCR recupera ficam sinalizadas no resultado (`needs_ocr`); o job conclui mesmo
    assim, pois a extração nativa terminou. O OCR entra na Fase 4.

    Garantias: um job cancelado ou já iniciado não é executado de novo, e se o usuário cancelar
    enquanto o worker trabalha, o resultado é descartado em vez de sobrescrever o cancelamento.
    """
    with factory() as session:
        job = jobs.start(session, job_id, redelivered=redelivered)
        if job is None:
            session.rollback()
            logger.info("job_skipped", job_id=str(job_id), redelivered=redelivered)
            return {"skipped": True}
        document = session.get(Document, job.document_id)
        if document is None:  # apagado entre o enfileiramento e a execução
            session.rollback()
            return {"skipped": True}
        document_id = str(document.id)
        key, sha256, size = document.storage_key, document.sha256, document.size_bytes
        kind, page_count = document.kind, document.page_count
        options = document.options or {}
        pages_option = options.get("pages")
        session.commit()

    bind_context(job_id=str(job_id), document_id=document_id)
    logger.info("job_started", redelivered=redelivered)

    try:
        integrity = verify_original(storage, key=key, sha256=sha256, size_bytes=size)
        extraction = run_extraction(
            factory,
            storage,
            settings,
            job_id=job_id,
            storage_key=key,
            kind=kind,
            page_count=page_count,
            pages_option=pages_option,
            ocr_engine=options.get("engine", "auto"),
            ocr_language=options.get("language", "por"),
            ocr_dpi=options.get("dpi", 300),
            script=extractor_script,
        )
        if extraction.cancelled:
            logger.info("job_result_discarded", reason="cancelled_or_deleted")
            return {"skipped": True}
        outcome: dict[str, Any] = {
            "target": JobStatus.COMPLETED,
            "fields": {"details": {"stages": [integrity, extraction.stage]}},
        }
    except (IntegrityCheckError, ExtractionError) as error:
        outcome = {
            "target": JobStatus.FAILED,
            "fields": {"error_code": error.code, "error_message": error.message},
        }
    except Exception:
        logger.exception("job_crashed")
        outcome = {
            "target": JobStatus.FAILED,
            "fields": {
                "error_code": "internal_error",
                "error_message": "Erro interno no processamento.",
            },
        }

    with factory() as session:
        final = jobs.transition(
            session,
            job_id,
            outcome["target"],
            from_states=frozenset({JobStatus.RUNNING}),
            finished_at=datetime.now(UTC),
            **outcome["fields"],
        )
        session.commit()
    if final is None:
        # O usuário cancelou (ou apagou o documento) depois da última página: o job fica como ele
        # deixou, e o que foi extraído não pode sobrar órfão.
        with factory() as session:
            current = jobs.get(session, job_id)
            if current is None or current.status is JobStatus.CANCELLED:
                page_results.clear(session, job_id)
                session.commit()
        logger.info("job_result_discarded", reason="cancelled_or_deleted")
        return {"skipped": True}
    logger.info("job_finished", status=final.status.value)
    return {"status": final.status.value}
