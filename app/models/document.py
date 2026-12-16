import uuid
from typing import Any

from sqlalchemy import BigInteger, ForeignKey, Index, Integer, String, UniqueConstraint, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.jobs import JobStatus
from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, enum_column


class Document(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "documents"
    __table_args__ = (
        # Deduplicação por conteúdo, por dono. Também cobre a corrida de dois uploads iguais.
        UniqueConstraint("owner_id", "sha256", name="uq_documents_owner_id_sha256"),
        Index("ix_documents_owner_id_created_at", "owner_id", "created_at"),
        Index("ix_documents_owner_id_status", "owner_id", "status"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # Nome enviado pelo cliente, saneado. Só para exibição: nunca vira caminho em disco.
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    # Tipo detectado pela assinatura do arquivo, não o declarado pelo cliente.
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    # Chave no storage, gerada pelo servidor. Interna: não é exposta pela API.
    storage_key: Mapped[str] = mapped_column(String(255), nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, nullable=False)
    options: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    # Espelho do estado do job mais recente, para filtrar a listagem sem join.
    status: Mapped[JobStatus] = mapped_column(
        enum_column(JobStatus, "status"), nullable=False, default=JobStatus.QUEUED
    )
