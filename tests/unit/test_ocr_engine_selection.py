"""Seleção automática e explícita dos motores OCR disponíveis."""

from unittest.mock import patch

from app.pipeline.ocr.paddle.engine import PaddleEngine
from app.pipeline.ocr.rapidocr.engine import RapidEngine
from app.services.extraction import select_ocr_engine


def test_auto_prefers_paddle_when_available() -> None:
    with patch("app.services.extraction.paddle_available", return_value=True):
        assert type(select_ocr_engine("auto", "gpu")) is PaddleEngine
        assert type(select_ocr_engine("rapidocr", "gpu")) is RapidEngine


def test_auto_uses_rapid_when_paddle_unavailable() -> None:
    with patch("app.services.extraction.paddle_available", return_value=False):
        assert type(select_ocr_engine("auto", "cpu")) is RapidEngine
        assert select_ocr_engine("paddle", "cpu") is None


def test_tesseract_is_handled_separately() -> None:
    assert select_ocr_engine("tesseract", "cpu") is None
