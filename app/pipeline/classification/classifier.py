"""Classificação de páginas por cobertura. Pura: recebe medidas, devolve a decisão.

Calibrada com o documento misto real do projeto (tests/fixtures/documents):

    página 1   2769 caracteres, imagem 0,04% da página              -> DIGITAL
    páginas 2,3  ~130 caracteres (só o cabeçalho), 2 imagens = 64%   -> SCANNED

Ou seja, "tem camada de texto" NÃO basta: as páginas 2 e 3 têm texto nativo e mesmo assim o
conteúdo está nas imagens. O sinal é a cobertura de cada tipo de conteúdo.
"""

from dataclasses import dataclass

from app.domain.results import BBox, PageClass, PageSignals, PageStatus, ResultWarning
from app.pipeline.classification.geometry import merge_touching

# Uma imagem só conta como conteúdo se cobrir ao menos 1% da página (descarta logotipos e selos).
SIGNIFICANT_IMAGE_AREA = 0.01
# Raster ocupando mais da metade da página: o conteúdo principal é imagem.
DOMINANT_IMAGE_COVERAGE = 0.50
# A partir daqui há uma região raster relevante, mesmo com texto nativo ao lado.
PARTIAL_IMAGE_COVERAGE = 0.10
# Texto nativo que cobre isto da página é conteúdo de verdade, não só um cabeçalho.
SUBSTANTIAL_TEXT_COVERAGE = 0.10
# Abaixo disto o texto nativo é pouco demais para ser "a camada de texto" da página.
MIN_RELIABLE_CHARS = 20
# Fração de glifos sem significado acima da qual a camada de texto não é confiável.
MAX_INVALID_RATIO = 0.10
# Fração de texto invisível que caracteriza um PDF "pesquisável" (OCR de terceiros sob a imagem).
INVISIBLE_TEXT_RATIO = 0.80
# Muitos desenhos e nenhum texto: pode ser texto convertido em curvas.
VECTOR_HEAVY_PATHS = 50


@dataclass(frozen=True)
class Classification:
    page_class: PageClass
    status: PageStatus
    ocr_regions: list[BBox]
    warnings: list[ResultWarning]


def _warn(code: str, message: str) -> ResultWarning:
    return ResultWarning(code=code, message=message)


def _decide(signals: PageSignals) -> tuple[PageClass, list[ResultWarning]]:
    chars = signals.native_chars
    notes: list[ResultWarning] = []

    if chars == 0 and signals.image_count == 0:
        if signals.path_count >= VECTOR_HEAVY_PATHS:
            notes.append(
                _warn(
                    "vector_only_content",
                    "A página só tem desenhos vetoriais, sem texto: pode ser texto em curvas.",
                )
            )
            return PageClass.UNKNOWN, notes
        if signals.small_image_count:
            notes.append(
                _warn("small_images_ignored", "Só há imagens pequenas na página; foram ignoradas.")
            )
        return PageClass.EMPTY, notes

    if chars and signals.invalid_chars / chars > MAX_INVALID_RATIO:
        notes.append(
            _warn(
                "unreliable_text_layer",
                "A camada de texto tem muitos glifos sem mapeamento (fonte sem ToUnicode?) "
                "e não é confiável.",
            )
        )
        return PageClass.UNKNOWN, notes

    if chars >= MIN_RELIABLE_CHARS and signals.invisible_chars / chars >= INVISIBLE_TEXT_RATIO:
        notes.append(
            _warn(
                "third_party_ocr_layer",
                "O texto é invisível sobre uma imagem: parece o resultado de um OCR anterior. "
                "Foi aproveitado como está; a qualidade dele não foi verificada.",
            )
        )
        return PageClass.DIGITAL, notes

    coverage = signals.image_coverage
    if coverage >= DOMINANT_IMAGE_COVERAGE:
        if signals.text_coverage >= SUBSTANTIAL_TEXT_COVERAGE:
            return PageClass.MIXED, notes
        if chars:
            notes.append(
                _warn(
                    "partial_native_text",
                    "A camada de texto nativa é só uma parte da página (ex.: cabeçalho); "
                    "o conteúdo principal está em imagens.",
                )
            )
        return PageClass.SCANNED, notes

    if coverage >= PARTIAL_IMAGE_COVERAGE:
        return (PageClass.MIXED if chars >= MIN_RELIABLE_CHARS else PageClass.SCANNED), notes

    if chars:
        return PageClass.DIGITAL, notes
    return PageClass.SCANNED, notes  # só uma imagem pequena e nada de texto: é raster


def classify(
    *, width: float, height: float, signals: PageSignals, image_boxes: list[BBox]
) -> Classification:
    page_class, notes = _decide(signals)
    if page_class in (PageClass.DIGITAL, PageClass.EMPTY):
        status = PageStatus.EMPTY if page_class is PageClass.EMPTY else PageStatus.EXTRACTED
        return Classification(page_class, status, [], notes)

    if page_class is PageClass.UNKNOWN or not image_boxes:
        regions: list[BBox] = [(0.0, 0.0, width, height)]  # sem saber onde, a página inteira
    else:
        regions = merge_touching(image_boxes)
    return Classification(page_class, PageStatus.NEEDS_OCR, regions, notes)
