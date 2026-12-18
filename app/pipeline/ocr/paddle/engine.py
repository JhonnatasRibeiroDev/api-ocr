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
    root = Path(os.environ.get("PADDLE_MODEL_DIR", "/data/models/paddle-vl"))
    bundled = Path("/opt/ocr-models/paddle-vl")
    return any(
        (candidate / "PaddleOCR-VL-1.8_infer" / "config.json").is_file()
        and (candidate / "PaddleOCR-VL-1.8_infer" / "model.safetensors").is_file()
        and all(
            (candidate / "PP-DocLayoutV4_infer" / filename).is_file()
            for filename in ("inference.json", "inference.pdiparams")
        )
        for candidate in (root, bundled)
    )


class PaddleEngine(RapidEngine):
    def __init__(self, device: str) -> None:
        super().__init__(device, script=Path(__file__).with_name("child.py"))

    def info(self) -> EngineRef:
        return EngineRef(
            name="paddle", version=f"{importlib.metadata.version('paddleocr')} / VL 1.8"
        )
