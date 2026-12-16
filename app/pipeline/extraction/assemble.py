"""Do evento bruto do extrator ao `PageResult` canônico. Puro: sem processo, sem banco.

O extrator só mede e transcreve; quem normaliza, mede cobertura e classifica é este módulo, para
que as decisões sejam testáveis com dados sintéticos e com PDFs reais sem subprocesso no meio.
"""

from typing import Any

from app.domain.results import (
    BBox,
    BlockSource,
    EngineRef,
    PageClass,
    PageError,
    PageResult,
    PageSignals,
    PageStatus,
    ResultWarning,
    TextBlock,
    Word,
)
from app.pipeline.classification.classifier import SIGNIFICANT_IMAGE_AREA, classify
from app.pipeline.classification.geometry import area, clip, union_area
from app.pipeline.extraction.runner import PageFailure
from app.pipeline.normalization.text import is_invalid_char, normalize_text, strip_unstorable


def _box(values: Any) -> BBox:
    x0, y0, x1, y1 = (float(v) for v in values)
    return (x0, y0, x1, y1)


def _blocks(
    raw_lines: list[dict[str, Any]], page: int, engine: EngineRef
) -> tuple[list[TextBlock], int]:
    """Linhas normalizadas, na ordem do fluxo nativo, e quantos glifos inválidos havia."""
    blocks: list[TextBlock] = []
    invalid = 0
    for line in raw_lines:
        original = str(line["text"])
        invalid += sum(1 for char in original if is_invalid_char(char))
        text = normalize_text(original)
        if not text:  # a linha só tinha ruído técnico (controles, espaços)
            continue
        raw_text = strip_unstorable(original)  # o banco recusa NUL e surrogates isolados
        words = [
            Word(text=word_text, bbox=_box(word["bbox"]))
            for word in line.get("words", [])
            if (word_text := normalize_text(str(word["text"])))
        ]
        order = len(blocks)
        blocks.append(
            TextBlock(
                id=f"p{page}-l{order}",
                order=order,
                text=text,
                raw_text=raw_text if raw_text != text else None,
                bbox=_box(line["bbox"]),
                source=BlockSource.NATIVE,
                engine=engine.name,
                words=words or None,
            )
        )
    return blocks, invalid


def build_page_result(raw: dict[str, Any], engine: EngineRef) -> PageResult:
    page = int(raw["page"])
    width, height = float(raw["width"]), float(raw["height"])
    page_area = width * height

    blocks, invalid = _blocks(raw["lines"], page, engine)

    # Imagens: só contam como conteúdo as que cobrem ao menos 1% da página (logotipos e selos não).
    clipped = [clip(_box(b), width, height) for b in raw["images"]]
    significant = [
        b for b in clipped if page_area and area(b) / page_area >= SIGNIFICANT_IMAGE_AREA
    ]
    image_total = int(raw["image_total"])

    signals = PageSignals(
        native_chars=int(raw["chars"]),
        invalid_chars=invalid,
        invisible_chars=int(raw["invisible_chars"]),
        text_coverage=_coverage([clip(b.bbox, width, height) for b in blocks], page_area),
        image_coverage=_coverage(significant, page_area),
        image_count=len(significant),
        small_image_count=max(image_total - len(significant), 0),
        path_count=int(raw["paths"]),
    )
    decision = classify(width=width, height=height, signals=signals, image_boxes=significant)

    warnings = list(decision.warnings)
    if raw.get("truncated"):
        warnings.append(
            ResultWarning(
                code="text_truncated",
                message=(
                    "A página tem mais texto do que o limite de extração: o excedente foi ignorado."
                ),
            )
        )
    return PageResult(
        page=page,
        width=width,
        height=height,
        unit=raw["unit"],
        rotation=int(raw["rotation"]),
        classification=decision.page_class,
        status=decision.status,
        text="\n".join(block.text for block in blocks),
        blocks=blocks,
        ocr_regions=decision.ocr_regions,
        signals=signals,
        warnings=warnings,
        engines=[engine],
    )


def failed_page(failure: PageFailure, engine: EngineRef | None) -> PageResult:
    """Página que não pôde ser extraída. As medidas são 0: não foram obtidas, não são "zero"."""
    return PageResult(
        page=failure.number,
        width=0.0,
        height=0.0,
        unit="pt",
        rotation=0,
        classification=PageClass.UNKNOWN,
        status=PageStatus.FAILED,
        text="",
        blocks=[],
        ocr_regions=[],
        signals=PageSignals(
            native_chars=0,
            invalid_chars=0,
            invisible_chars=0,
            text_coverage=0.0,
            image_coverage=0.0,
            image_count=0,
            small_image_count=0,
            path_count=0,
        ),
        warnings=[],
        engines=[engine] if engine else [],
        error=PageError(code=failure.code, message=failure.message),
    )


def _coverage(boxes: list[BBox], page_area: float) -> float:
    if page_area <= 0:
        return 0.0
    return min(union_area(boxes) / page_area, 1.0)
