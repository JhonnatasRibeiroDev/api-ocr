"""Etapa de extração do processamento: lê o original e grava um resultado por página.

Cada página é gravada e confirmada assim que fica pronta: se o worker morrer no meio, nada do que
já foi extraído se perde na memória (a reentrega recomeça limpando e refazendo, ver abaixo), e o
andamento fica visível em `jobs.details` enquanto o job roda.
"""

import time
import uuid
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.logging import get_logger
from app.domain.results import EngineRef, PageStatus, ResultWarning
from app.pipeline.extraction.assemble import build_page_result, failed_page
from app.pipeline.extraction.runner import (
    EXTRACTOR_SCRIPT,
    ExtractionFatal,
    Opened,
    PageFailure,
    PipelineTimeout,
    RawPage,
    extract,
)
from app.pipeline.ocr.paddle.engine import PaddleEngine
from app.pipeline.ocr.paddle.engine import available as paddle_available
from app.pipeline.ocr.process import recognize_page
from app.pipeline.ocr.rapidocr.engine import RapidEngine
from app.pipeline.ocr.tesseract.engine import TesseractEngine
from app.repositories import jobs, page_results
from app.security.uploads import parse_page_spec
from app.storage.base import ObjectNotFoundError, Storage

logger = get_logger(__name__)

_CANCEL_POLL_SECONDS = 2.0


class ExtractionError(Exception):
    """O job não pode continuar. `code` e `message` vão para o usuário, sem detalhe interno."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class ExtractionOutcome:
    """`stage` descreve a etapa para `jobs.details`; `cancelled` diz que o job foi interrompido."""

    stage: dict[str, Any]
    cancelled: bool = False


class _CancellationProbe:
    """Pergunta ao banco, no máximo a cada poucos segundos, se o job continua em execução."""

    def __init__(self, factory: sessionmaker[Session], job_id: uuid.UUID) -> None:
        self._factory = factory
        self._job_id = job_id
        self._checked_at = 0.0
        self.stopped = False

    def __call__(self) -> bool:
        if self.stopped:
            return True
        now = time.monotonic()
        if now - self._checked_at >= _CANCEL_POLL_SECONDS:
            self._checked_at = now
            with self._factory() as session:
                self.stopped = not jobs.is_running(session, self._job_id)
        return self.stopped


def _discard(factory: sessionmaker[Session], job_id: uuid.UUID) -> None:
    """Remove o que foi gravado: um job que não terminou não deixa resultado parcial para trás."""
    with factory() as session:
        page_results.clear(session, job_id)
        session.commit()


def select_pages(pages_option: str | None, page_count: int) -> list[int]:
    if pages_option and pages_option.strip():
        return parse_page_spec(pages_option.strip(), page_count)
    return list(range(1, page_count + 1))


def select_ocr_engine(requested: str, device: str) -> RapidEngine | None:
    """Prefere Paddle quando instalado; seleção explícita nunca muda de motor."""
    if requested in {"auto", "paddle"} and paddle_available():
        return PaddleEngine(device)
    if requested in {"auto", "rapidocr"}:
        return RapidEngine(device)
    return None


def run_extraction(
    factory: sessionmaker[Session],
    storage: Storage,
    settings: Settings,
    *,
    job_id: uuid.UUID,
    storage_key: str,
    kind: str,
    page_count: int,
    pages_option: str | None,
    ocr_engine: str = "auto",
    ocr_language: str = "por",
    ocr_dpi: int = 300,
    script: Path = EXTRACTOR_SCRIPT,
) -> ExtractionOutcome:
    started = time.perf_counter()
    selected = select_pages(pages_option, page_count)
    probe = _CancellationProbe(factory, job_id)
    deadline = time.monotonic() + settings.pipeline_timeout_seconds
    engine: EngineRef | None = None
    statuses: Counter[PageStatus] = Counter()
    needing_ocr: list[int] = []
    failed: list[dict[str, Any]] = []
    done = 0

    with factory() as session:
        # Reentrega: um resultado parcial de uma tentativa anterior não pode se misturar com este.
        page_results.clear(session, job_id)
        session.commit()

    extractor_kind = "pdf" if kind == "pdf" else "image"
    ocr = select_ocr_engine(ocr_engine, settings.ocr_device)
    try:
        with storage.local_path(storage_key) as path:
            events = extract(
                path,
                extractor_kind,
                selected,
                settings,
                deadline=deadline,
                should_stop=probe,
                script=script,
            )
            try:
                for event in events:
                    if isinstance(event, Opened):
                        engine = event.engine
                        continue
                    if engine is None:  # o runner sempre anuncia `Opened` antes de qualquer página
                        raise ExtractionError("extraction_failed", "Falha ao abrir o arquivo.")
                    result = (
                        build_page_result(event.data, engine)
                        if isinstance(event, RawPage)
                        else failed_page(event, engine)
                    )
                    if result.status is PageStatus.NEEDS_OCR and (
                        ocr is not None or ocr_engine == "tesseract"
                    ):
                        try:
                            result = recognize_page(
                                path,
                                extractor_kind,
                                result,
                                ocr if ocr is not None else TesseractEngine(),
                                language=ocr_language,
                                dpi=ocr_dpi,
                                memory_mb=settings.extractor_memory_limit_mb,
                                max_pixels=settings.ocr_max_render_pixels,
                                image_metadata=event.data if isinstance(event, RawPage) else None,
                                deadline=min(
                                    deadline, time.monotonic() + settings.ocr_page_timeout_seconds
                                ),
                            )
                        except Exception:
                            if time.monotonic() >= deadline:
                                raise PipelineTimeout from None
                            logger.exception("ocr_page_failed", page=result.page)
                            result.warnings.append(
                                ResultWarning(
                                    code="ocr_failed",
                                    message="Não foi possível reconhecer esta página por OCR.",
                                )
                            )
                    if result.status is PageStatus.NEEDS_OCR and ocr_engine in {
                        "paddle",
                    }:
                        result.warnings.append(
                            ResultWarning(
                                code="ocr_engine_unavailable",
                                message="O motor de OCR selecionado ainda não está disponível.",
                            )
                        )
                    done += 1
                    statuses[result.status] += 1
                    if result.status is PageStatus.NEEDS_OCR:
                        needing_ocr.append(result.page)
                    if isinstance(event, PageFailure):
                        failed.append({"page": event.number, "code": event.code})
                    progress = {
                        "progress": {
                            "stage": "native_extraction",
                            "done": done,
                            "total": len(selected),
                        }
                    }
                    with factory() as session:
                        page_results.save(session, job_id, result)
                        still_running = jobs.report_progress(session, job_id, progress)
                        session.commit()
                    if not still_running:
                        probe.stopped = True
                        break
            finally:
                events.close()  # mata o subprocesso agora, sem esperar o coletor de lixo
    except ObjectNotFoundError:
        _discard(factory, job_id)
        raise ExtractionError(
            "original_missing", "O arquivo original não foi encontrado."
        ) from None
    except ExtractionFatal as error:
        _discard(factory, job_id)
        raise ExtractionError(error.code, str(error)) from None
    except PipelineTimeout:
        _discard(factory, job_id)
        raise ExtractionError(
            "pipeline_timeout", "O processamento excedeu o tempo máximo permitido."
        ) from None
    except Exception:
        _discard(factory, job_id)
        raise

    finally:
        if ocr is not None:
            ocr.close()

    if probe.stopped:  # cancelado (ou apagado) durante a extração
        _discard(factory, job_id)
        return ExtractionOutcome(
            stage={"name": "native_extraction", "status": "cancelled"}, cancelled=True
        )

    if selected and statuses[PageStatus.FAILED] == len(selected):
        _discard(factory, job_id)
        raise ExtractionError(
            "extraction_failed", "Não foi possível extrair o texto de nenhuma página do documento."
        )

    stage: dict[str, Any] = {
        "name": "native_extraction",
        "status": "completed",
        "duration_ms": round((time.perf_counter() - started) * 1000, 2),
        "engine": engine.model_dump() if engine else None,
        "pages_selected": len(selected),
        "pages_by_status": {status.value: count for status, count in sorted(statuses.items())},
        "pages_needing_ocr": needing_ocr,
        "pages_failed": failed,
    }
    return ExtractionOutcome(stage=stage)
