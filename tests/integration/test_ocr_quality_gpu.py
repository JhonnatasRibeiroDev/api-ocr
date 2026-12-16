"""Regressão óptica real para o PDF misto com imagens comprimidas horizontalmente."""

import os
import time
from pathlib import Path

import pytest

from app.core.config import Settings
from app.domain.results import BlockSource, PageStatus
from app.pipeline.extraction.assemble import build_page_result
from app.pipeline.extraction.runner import Opened, RawPage, extract
from app.pipeline.ocr.paddle.engine import PaddleEngine
from app.pipeline.ocr.process import recognize_page

PDF = Path(__file__).resolve().parents[1] / "fixtures/documents/diario-assembleia-pi-2014-03-21.pdf"


@pytest.mark.integration
@pytest.mark.skipif(os.environ.get("OCR_TEST_GPU") != "1", reason="requer PaddleOCR e GPU NVIDIA")
def test_recognizes_compressed_columns_on_gpu() -> None:
    settings = Settings(database_url="postgresql://unused", redis_url="redis://unused")
    deadline = time.monotonic() + 300
    native = None
    recognized = False
    engine = PaddleEngine("gpu")
    try:
        for event in extract(PDF, "pdf", [2], settings, deadline=deadline):
            if isinstance(event, Opened):
                native = event.engine
            if not isinstance(event, RawPage):
                continue
            assert native is not None
            page = build_page_result(event.data, native)
            result = recognize_page(
                PDF,
                "pdf",
                page,
                engine,
                language="por",
                dpi=300,
                memory_mb=2048,
                max_pixels=40_000_000,
                deadline=deadline,
                image_metadata=event.data,
            )
            assert result.status is PageStatus.EXTRACTED
            blocks = [block for block in result.blocks if block.source is BlockSource.OCR]
            text = "\n".join(block.text for block in blocks)
            assert "OBJETO: Renovação do Termo Contratual" in text
            assert "CONTRATADO: CEARÁ TÁXI AÉREO LTDA" in text
            assert "fornecimento e instalação de ar condicionados" in text
            assert "188.360,00" in text
            assert any(
                "Teresina" in block.text and "04" in block.text and "2014" in block.text
                for block in blocks
            )
            assert all(
                0 <= b.bbox[0] < b.bbox[2] <= page.width
                and 0 <= b.bbox[1] < b.bbox[3] <= page.height
                for b in blocks
            )
            recognized = True
    finally:
        engine.close()
    assert recognized
