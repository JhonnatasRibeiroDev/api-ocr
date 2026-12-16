"""Adaptador PaddleOCR: compartilha o protocolo e o ciclo de vida do processo OCR."""

import importlib.metadata
import importlib.util
import os
from pathlib import Path

from app.domain.results import EngineRef
from app.pipeline.ocr.rapidocr.engine import RapidEngine


def available() -> bool:
    """Verifica instalação e modelos sem carregar a biblioteca nem inicializar CUDA."""
    if importlib.util.find_spec("paddle") is None or importlib.util.find_spec("paddleocr") is None:
        return False
    root = Path(os.environ.get("PADDLE_MODEL_DIR", "/data/models/paddle"))
    bundled = Path("/opt/ocr-models/paddle")
    return any(
        all(
            (candidate / model / filename).is_file()
            for model in ("PP-OCRv5_mobile_det_infer", "latin_PP-OCRv5_mobile_rec_infer")
            for filename in ("inference.json", "inference.pdiparams", "inference.yml")
        )
        for candidate in (root, bundled)
    )


class PaddleEngine(RapidEngine):
    def __init__(self, device: str) -> None:
        super().__init__(device, script=Path(__file__).with_name("child.py"))

    def info(self) -> EngineRef:
        return EngineRef(name="paddle", version=importlib.metadata.version("paddleocr"))
