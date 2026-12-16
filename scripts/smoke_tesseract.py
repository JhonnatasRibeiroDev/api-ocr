"""Teste manual com motor real: python scripts/smoke_tesseract.py caminho.pdf."""

import sys
import time
from pathlib import Path

from app.core.config import Settings
from app.domain.results import BlockSource, PageStatus
from app.pipeline.extraction.assemble import build_page_result
from app.pipeline.extraction.runner import Opened, RawPage, extract
from app.pipeline.ocr.process import recognize_page
from app.pipeline.ocr.tesseract.engine import TesseractEngine


def main() -> None:
    path = Path(sys.argv[1])
    settings = Settings(database_url="postgresql://unused", redis_url="redis://unused")
    deadline = time.monotonic() + 180
    ref = None
    for event in extract(path, "pdf", [2], settings, deadline=deadline):
        if isinstance(event, Opened):
            ref = event.engine
        elif isinstance(event, RawPage):
            if ref is None:
                raise RuntimeError("Motor de extração não informado")
            page = build_page_result(event.data, ref)
            if page.status is not PageStatus.NEEDS_OCR:
                raise RuntimeError("A página não foi classificada para OCR")
            result = recognize_page(
                path,
                "pdf",
                page,
                TesseractEngine(),
                language="por",
                dpi=300,
                memory_mb=2048,
                max_pixels=100_000_000,
                deadline=deadline,
            )
            ocr = [block for block in result.blocks if block.source is BlockSource.OCR]
            if result.status is not PageStatus.EXTRACTED or not ocr:
                raise RuntimeError("Nenhum texto reconhecido")
            if not all(
                0 <= b.bbox[0] < b.bbox[2] <= result.width
                and 0 <= b.bbox[1] < b.bbox[3] <= result.height
                for b in ocr
            ):
                raise RuntimeError("Coordenadas fora da página")
            print(f"OCR real: {len(ocr)} linhas; motor {result.engines[-1].version}")  # noqa: T201
            return
    raise RuntimeError("A página não foi extraída")


if __name__ == "__main__":
    main()
