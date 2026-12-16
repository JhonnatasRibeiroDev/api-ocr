import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.results import PageClass, PageStatus
from app.models.base import Base, enum_column


class PageRecord(Base):
    """Resultado de UMA página de UM job (modelo canônico em `app.domain.results`).

    Colunas escalares servem à listagem e a filtros sem desserializar nada; o conteúdo pesado
    (blocos com coordenadas) fica em JSONB e só é lido quando a página é pedida.
    Reprocessar cria outro job, então os resultados de execuções anteriores não são sobrescritos.
    """

    __tablename__ = "page_results"
    __table_args__ = (CheckConstraint("page >= 1", name="page_positive"),)

    job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True
    )
    page: Mapped[int] = mapped_column(Integer, primary_key=True)
    classification: Mapped[PageClass] = mapped_column(
        enum_column(PageClass, "classification"), nullable=False
    )
    status: Mapped[PageStatus] = mapped_column(
        enum_column(PageStatus, "page_status"), nullable=False
    )
    width: Mapped[float] = mapped_column(Float, nullable=False)
    height: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str] = mapped_column(String(2), nullable=False)
    rotation: Mapped[int] = mapped_column(Integer, nullable=False)
    char_count: Mapped[int] = mapped_column(Integer, nullable=False)
    block_count: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    blocks: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    ocr_regions: Mapped[list[list[float]]] = mapped_column(JSONB, nullable=False)
    signals: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    warnings: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    engines: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    error: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
