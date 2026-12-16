import uuid
from collections.abc import Iterator
from typing import Any, cast

from sqlalchemy import CursorResult, delete, func, select
from sqlalchemy.orm import Session

from app.domain.results import PageResult, PageSummary, PageText
from app.models import PageRecord

_BATCH = 20  # linhas por ida ao banco ao percorrer um resultado grande


def save(session: Session, job_id: uuid.UUID, result: PageResult) -> None:
    dumped = result.model_dump(mode="json")
    session.add(
        PageRecord(
            job_id=job_id,
            page=result.page,
            classification=result.classification,
            status=result.status,
            width=result.width,
            height=result.height,
            unit=result.unit,
            rotation=result.rotation,
            char_count=len(result.text),
            block_count=len(result.blocks),
            text=result.text,
            blocks=dumped["blocks"],
            ocr_regions=dumped["ocr_regions"],
            signals=dumped["signals"],
            warnings=dumped["warnings"],
            engines=dumped["engines"],
            error=dumped["error"],
        )
    )
    session.flush()


def clear(session: Session, job_id: uuid.UUID) -> int:
    """Apaga os resultados do job (reentrega, cancelamento, falha total)."""
    outcome = session.execute(delete(PageRecord).where(PageRecord.job_id == job_id))
    return cast("CursorResult[Any]", outcome).rowcount


def _to_result(record: PageRecord) -> PageResult:
    return PageResult.model_validate(
        {
            "page": record.page,
            "width": record.width,
            "height": record.height,
            "unit": record.unit,
            "rotation": record.rotation,
            "classification": record.classification,
            "status": record.status,
            "text": record.text,
            "blocks": record.blocks,
            "ocr_regions": record.ocr_regions,
            "signals": record.signals,
            "warnings": record.warnings,
            "engines": record.engines,
            "error": record.error,
        }
    )


def get(session: Session, job_id: uuid.UUID, page: int) -> PageResult | None:
    record = session.get(PageRecord, (job_id, page))
    return _to_result(record) if record else None


def iter_results(session: Session, job_id: uuid.UUID) -> Iterator[PageResult]:
    """Páginas completas em ordem, sem carregar o resultado inteiro de uma vez."""
    stmt = (
        select(PageRecord)
        .where(PageRecord.job_id == job_id)
        .order_by(PageRecord.page)
        .execution_options(yield_per=_BATCH)
    )
    for record in session.scalars(stmt):
        yield _to_result(record)


def iter_texts(session: Session, job_id: uuid.UUID) -> Iterator[PageText]:
    stmt = (
        select(PageRecord.page, PageRecord.status, PageRecord.text)
        .where(PageRecord.job_id == job_id)
        .order_by(PageRecord.page)
        .execution_options(yield_per=_BATCH)
    )
    for page, status, text in session.execute(stmt):
        yield PageText(page=page, status=status, text=text)


def list_summaries(session: Session, job_id: uuid.UUID) -> list[PageSummary]:
    stmt = (
        select(
            PageRecord.page,
            PageRecord.width,
            PageRecord.height,
            PageRecord.unit,
            PageRecord.rotation,
            PageRecord.classification,
            PageRecord.status,
            PageRecord.char_count,
            PageRecord.block_count,
            func.jsonb_array_length(PageRecord.ocr_regions).label("ocr_region_count"),
            PageRecord.warnings,
            PageRecord.engines,
            PageRecord.error,
        )
        .where(PageRecord.job_id == job_id)
        .order_by(PageRecord.page)
    )
    return [PageSummary.model_validate(row._asdict()) for row in session.execute(stmt)]
