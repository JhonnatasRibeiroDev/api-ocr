import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domain.jobs import JobStatus
from app.security.uploads import parse_page_spec

Engine = Literal["auto", "paddle", "rapidocr", "tesseract"]
# Ancorado de propósito: o `pattern` do Pydantic procura em qualquer ponto da string (não é
# fullmatch), então sem ^...$ o valor "por;rm -rf" passaria. Este valor chega aos motores de OCR.
_LANGUAGE = r"^[a-z]{3}(\+[a-z]{3}){0,4}$"


class ProcessingOptions(BaseModel):
    """Opções de processamento enviadas com o upload."""

    model_config = ConfigDict(extra="forbid")

    language: str = Field(
        default="por", pattern=_LANGUAGE, description="Códigos ISO 639-2, ex.: por+eng."
    )
    dpi: int = Field(default=300, ge=72, le=600)
    engine: Engine = "auto"
    fallback: bool = True
    pages: str | None = Field(
        default=None, max_length=200, description="Ex.: 1-3,5. Vazio = todas."
    )
    tables: bool = True

    @field_validator("pages")
    @classmethod
    def _check_page_syntax(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        parse_page_spec(value.strip(), page_count=10**6)  # valida só a sintaxe aqui
        return value.strip()


class ProcessingOptionsForm(ProcessingOptions):
    """Variante para multipart/form-data.

    O FastAPI entrega ao modelo TODOS os campos do formulário, inclusive o(s) arquivo(s). Com
    `extra="forbid"` o upload seria recusado por causa do próprio arquivo, então aqui os extras são
    ignorados e campos desconhecidos são barrados à parte (`reject_unknown_form_fields`).
    """

    model_config = ConfigDict(extra="ignore")


OPTION_FIELDS = frozenset(ProcessingOptions.model_fields)


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    status: JobStatus
    attempts: int
    error_code: str | None
    error_message: str | None
    details: dict[str, Any] | None
    request_id: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    owner_id: uuid.UUID
    filename: str
    content_type: str
    kind: str
    size_bytes: int
    sha256: str
    page_count: int
    options: dict[str, Any]
    status: JobStatus
    created_at: datetime
    updated_at: datetime


class UploadResponse(BaseModel):
    document: DocumentOut
    job: JobOut
    duplicate: bool = Field(
        default=False,
        description=(
            "True se o mesmo conteúdo já existia para este usuário. Nenhum job novo foi criado."
        ),
    )


class BatchItemError(BaseModel):
    code: str
    detail: str


class BatchItem(BaseModel):
    filename: str
    outcome: Literal["accepted", "duplicate", "rejected"]
    document: DocumentOut | None = None
    job: JobOut | None = None
    error: BatchItemError | None = None


class BatchResponse(BaseModel):
    items: list[BatchItem]
    accepted: int
    duplicates: int
    rejected: int


class DocumentStatusOut(BaseModel):
    document_id: uuid.UUID
    status: JobStatus
    updated_at: datetime
    job: JobOut | None


DocumentSort = Literal[
    "created_at", "-created_at", "filename", "-filename", "size_bytes", "-size_bytes"
]
