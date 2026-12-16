"""Modelo canônico de resultado do processamento. Puro: sem banco, sem framework.

É o contrato que todas as fases seguintes respeitam (OCR, estrutura, qualidade, exportação). Mudar
o significado de um campo é uma quebra de contrato: aumente `SCHEMA_VERSION`. Racional e decisões
em docs/adr/0011-modelo-canonico-de-resultado.md.

Coordenadas: `bbox = [x0, y0, x1, y1]` em **pontos** (1/72 pol) para PDF e em **pixels** para
imagens (`unit`), com origem no canto superior esquerdo da página *como é exibida* (rotação e
recorte já aplicados) e y crescendo para baixo. Serve direto para sobrepor ao render da página.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = "1.0"

BBox = tuple[float, float, float, float]
Unit = Literal["pt", "px"]


class PageClass(StrEnum):
    """O que há na página, decidido por cobertura de texto nativo versus imagem."""

    DIGITAL = "digital"  # camada de texto nativa confiável; nada a fazer por OCR
    SCANNED = "scanned"  # o conteúdo é raster (texto nativo ausente ou só um cabeçalho)
    MIXED = "mixed"  # texto nativo substancial E regiões raster relevantes
    EMPTY = "empty"  # sem texto, sem imagem relevante, sem desenho
    UNKNOWN = "unknown"  # não dá para confiar no que há (texto corrompido, só vetores)


class PageStatus(StrEnum):
    EXTRACTED = "extracted"  # o texto nativo é o conteúdo da página
    NEEDS_OCR = "needs_ocr"  # há conteúdo que só OCR recupera: o texto da página está incompleto
    EMPTY = "empty"
    FAILED = "failed"  # a extração falhou nesta página (ver `error`)


class BlockSource(StrEnum):
    NATIVE = "native"  # camada de texto do PDF
    OCR = "ocr"  # reservado: entra na Fase 4


class ResultWarning(BaseModel):
    code: str = Field(description="Código estável, para clientes de máquina.")
    message: str


class PageError(BaseModel):
    code: str
    message: str


class EngineRef(BaseModel):
    name: str
    version: str


class Word(BaseModel):
    text: str
    bbox: BBox


class TextBlock(BaseModel):
    """Uma linha de texto. A Fase 5 acrescenta estrutura (parágrafos, tabelas) por cima, sem
    alterar este bloco."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="Estável dentro do resultado, ex.: `p3-l12`.")
    type: Literal["line"] = "line"
    order: int = Field(description="Ordem de leitura na página, a partir de 0.")
    text: str = Field(description="Texto normalizado.")
    raw_text: str | None = Field(
        default=None, description="Texto como veio da fonte. Só aparece se a normalização o mudou."
    )
    bbox: BBox
    source: BlockSource
    engine: str = Field(description="Nome do motor (ver `engines` da página).")
    confidence: float | None = Field(
        default=None, description="Nulo no texto nativo: não existe confiança a inventar."
    )
    words: list[Word] | None = None


class PageSignals(BaseModel):
    """Os fatos medidos na página, sobre os quais a classificação se apoia. Guardados para que a
    decisão seja auditável e reprodutível."""

    native_chars: int = Field(description="Caracteres nativos que não são espaço.")
    invalid_chars: int = Field(
        description="U+FFFD, uso privado e controles: glifos sem mapeamento."
    )
    invisible_chars: int = Field(
        description="Texto em modo de renderização invisível (camada OCR)."
    )
    text_coverage: float = Field(
        description="Fração da área da página coberta por linhas de texto."
    )
    image_coverage: float = Field(description="Fração da página coberta por imagens relevantes.")
    image_count: int = Field(description="Imagens relevantes (>= 1% da página).")
    small_image_count: int
    path_count: int = Field(description="Objetos vetoriais (desenhos, linhas, texto em curvas).")


class PageResult(BaseModel):
    page: int = Field(ge=1, description="Número da página, a partir de 1.")
    width: float = Field(description="Largura na `unit`. 0 se a página falhou (não foi medida).")
    height: float = Field(description="Altura na `unit`. 0 se a página falhou (não foi medida).")
    unit: Unit
    rotation: int = Field(description="Rotação da página no arquivo: 0, 90, 180 ou 270.")
    classification: PageClass
    status: PageStatus
    text: str = Field(description="Texto da página: as linhas normalizadas, uma por linha.")
    blocks: list[TextBlock]
    ocr_regions: list[BBox] = Field(
        description="Regiões que só OCR recupera (imagens). Vazio se não há o que reconhecer."
    )
    signals: PageSignals
    warnings: list[ResultWarning]
    engines: list[EngineRef]
    error: PageError | None = None


# Estados em que o texto da página é o conteúdo completo da página.
COMPLETE_STATUSES = frozenset({PageStatus.EXTRACTED, PageStatus.EMPTY})


class PageSummary(BaseModel):
    """O que se sabe de uma página sem carregar o texto: serve à listagem e ao resumo do job."""

    page: int
    width: float
    height: float
    unit: Unit
    rotation: int
    classification: PageClass
    status: PageStatus
    char_count: int = Field(description="Caracteres do texto da página.")
    block_count: int
    ocr_region_count: int
    warnings: list[ResultWarning]
    engines: list[EngineRef]
    error: PageError | None = None


@dataclass(frozen=True)
class PageText:
    """Texto de uma página, para os exportadores que não precisam de coordenadas."""

    page: int
    status: PageStatus
    text: str
