"""Tarefas Celery: a de diagnóstico e a do pipeline documental."""

import os
import socket
import uuid
from typing import Any

from app import __version__
from app.core.config import get_settings
from app.core.logging import get_logger
from app.services.processing import run_job
from app.workers.celery_app import celery_app
from app.workers.runtime import get_session_factory, get_storage

logger = get_logger(__name__)


@celery_app.task(name="system.ping", bind=True)
def ping(self: Any, message: str = "ping") -> dict[str, Any]:
    """Devolve a mensagem recebida e quem a processou. Não toca em banco nem em OCR."""
    logger.info("ping_received", message=message)
    return {
        "reply": message,
        "worker_host": socket.gethostname(),
        "worker_pid": os.getpid(),
        "task_id": self.request.id,
        "version": __version__,
    }


@celery_app.task(name="documents.process", bind=True)
def process_document(self: Any, job_id: str) -> dict[str, Any]:
    """Processa um job do pipeline (a lógica está em `app.services.processing.run_job`)."""
    redelivered = bool((self.request.delivery_info or {}).get("redelivered"))
    return run_job(
        get_session_factory(),
        get_storage(),
        get_settings(),
        uuid.UUID(job_id),
        redelivered=redelivered,
    )
