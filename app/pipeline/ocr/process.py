"""Aplica OCR às regiões classificadas, mantendo coordenadas na unidade da página."""

import io
import time
from pathlib import Path
from typing import Any

from PIL import Image

from app.domain.results import BlockSource, PageResult, PageStatus, TextBlock
from app.pipeline.normalization.text import normalize_text, strip_unstorable
from app.pipeline.ocr.aspect import correction_for_region
from app.pipeline.ocr.base import OCREngine
from app.pipeline.ocr.render import render_region
from app.pipeline.preprocessing.image import prepare_image


def recognize_page(
    path: Path,
    kind: str,
    page: PageResult,
    engine: OCREngine,
    *,
    language: str,
    dpi: int,
    memory_mb: int,
    max_pixels: int,
    deadline: float,
    image_metadata: dict[str, Any] | None = None,
    binarize: bool | None = None,
) -> PageResult:
    """Retorna a página completa apenas quando todas as regiões foram reconhecidas."""
    engine.validate_language(language)
    ref = engine.info()
    if binarize is None:
        # PaddleOCR-VL aproveita tons e bordas do scan; outros motores mantêm a entrada
        # binarizada que já recebiam.
        binarize = ref.name != "paddle"
    blocks = list(page.blocks)
    for region in page.ocr_regions:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("OCR deadline exceeded")
        image = render_region(
            path,
            kind,
            page,
            region,
            dpi=dpi,
            memory_mb=memory_mb,
            max_pixels=max_pixels,
            timeout=remaining,
        )
        with Image.open(io.BytesIO(image)) as raster:
            width, height = raster.size
        sx = (region[2] - region[0]) / width
        sy = (region[3] - region[1]) / height
        scale_x, scale_y = correction_for_region(region, image_metadata)
        prepared = prepare_image(
            image,
            scale_x=scale_x,
            scale_y=scale_y,
            max_pixels=max_pixels,
            binarize=binarize,
        )
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("OCR deadline exceeded")
        for line in engine.recognize(
            prepared.png, language, remaining, sensitive=scale_x > 1 or scale_y > 1
        ):
            text = normalize_text(line.text)
            if not text:
                continue
            x0, y0, x1, y1 = prepared.original_box(line.bbox)
            if x1 <= x0 or y1 <= y0:
                continue
            box = (
                max(region[0], region[0] + x0 * sx),
                max(region[1], region[1] + y0 * sy),
                min(region[2], region[0] + x1 * sx),
                min(region[3], region[1] + y1 * sy),
            )
            order = len(blocks)
            raw = strip_unstorable(line.text)
            blocks.append(
                TextBlock(
                    id=f"p{page.page}-l{order}",
                    order=order,
                    text=text,
                    raw_text=raw if raw != text else None,
                    bbox=box,
                    source=BlockSource.OCR,
                    engine=ref.name,
                    confidence=line.confidence,
                )
            )
    if len(blocks) == len(page.blocks):
        raise ValueError("OCR did not recognize any text")
    return page.model_copy(
        update={
            "blocks": blocks,
            "text": "\n".join(b.text for b in blocks),
            "status": PageStatus.EXTRACTED,
            "ocr_regions": [],
            "engines": [*page.engines, ref],
        }
    )
