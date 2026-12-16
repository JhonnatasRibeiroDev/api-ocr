"""Teste manual de inferência real: smoke_rapidocr.py documento.pdf cpu|gpu."""

import sys
import time
from pathlib import Path

from app.core.config import Settings
from app.domain.results import BlockSource, PageStatus
from app.pipeline.extraction.assemble import build_page_result
from app.pipeline.extraction.runner import Opened, RawPage, extract
from app.pipeline.ocr.process import recognize_page
from app.pipeline.ocr.rapidocr.engine import RapidEngine


def main() -> None:
    path, device = Path(sys.argv[1]), sys.argv[2]
    settings = Settings(database_url="postgresql://unused", redis_url="redis://unused")
    deadline = time.monotonic() + 600
    native = None
    engine = RapidEngine(device)
    count = 0
    try:
        for event in extract(path, "pdf", [2, 3], settings, deadline=deadline):
            if isinstance(event, Opened):
                native = event.engine
            elif isinstance(event, RawPage):
                if native is None:
                    raise RuntimeError("Motor de extração não informado")
                page = build_page_result(event.data, native)
                if page.status is not PageStatus.NEEDS_OCR:
                    raise RuntimeError("A página não foi classificada para OCR")
                result = recognize_page(
                    path,
                    "pdf",
                    page,
                    engine,
                    language="por",
                    dpi=300,
                    memory_mb=2048,
                    max_pixels=100_000_000,
                    deadline=deadline,
                )
                blocks = [block for block in result.blocks if block.source is BlockSource.OCR]
                if result.status is not PageStatus.EXTRACTED or not blocks:
                    raise RuntimeError("Nenhum texto reconhecido")
                if not all(
                    0 <= b.bbox[0] < b.bbox[2] <= page.width
                    and 0 <= b.bbox[1] < b.bbox[3] <= page.height
                    for b in blocks
                ):
                    raise RuntimeError("Coordenadas fora da página")
                count += 1
                print(f"Página {page.page}: {len(blocks)} linhas ({device})")  # noqa: T201
        if count != 2:
            raise RuntimeError("Não foram reconhecidas as duas páginas")
    finally:
        engine.close()


if __name__ == "__main__":
    main()
