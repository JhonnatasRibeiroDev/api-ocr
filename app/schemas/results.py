import uuid

from pydantic import BaseModel, Field

from app.domain.results import EngineRef, PageResult, PageSummary


class ResultSummary(BaseModel):
    pages_selected: int = Field(description="Páginas processadas neste job (`options.pages`).")
    pages_by_status: dict[str, int]
    pages_needing_ocr: list[int] = Field(
        description="Páginas cujo conteúdo está em imagens: o texto delas está incompleto."
    )
    pages_failed: list[int]
    complete: bool = Field(
        description="Verdadeiro se todo o conteúdo está no texto: nenhuma página precisa de OCR "
        "nem falhou."
    )


class DocumentResultHeader(BaseModel):
    schema_version: str
    document_id: uuid.UUID
    job_id: uuid.UUID
    filename: str
    kind: str
    page_count: int = Field(description="Páginas do documento (não só as selecionadas).")
    engines: list[EngineRef]
    summary: ResultSummary


class DocumentResult(DocumentResultHeader):
    """Resultado completo. Coordenadas em `bbox = [x0, y0, x1, y1]`, origem no canto superior
    esquerdo da página como exibida, em `unit` (pt para PDF, px para imagem)."""

    pages: list[PageResult]


class PagesOut(BaseModel):
    document_id: uuid.UUID
    job_id: uuid.UUID
    schema_version: str
    page_count: int
    summary: ResultSummary
    items: list[PageSummary]
