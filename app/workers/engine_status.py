"""Resposta de inspeção do Celery: estado instalado, sem carregar modelos no processo HTTP."""

import importlib.metadata
import importlib.util
import os
import subprocess
from pathlib import Path
from typing import Any

from celery.worker.control import inspect_command

from app.core.config import get_settings
from app.pipeline.ocr.paddle.engine import available as paddle_available


def _version(distribution: str) -> str | None:
    try:
        return importlib.metadata.version(distribution)
    except importlib.metadata.PackageNotFoundError:
        return None


@inspect_command()
def ocr_engine_inventory(state: Any, **kwargs: Any) -> dict[str, Any]:
    """Avisa o que está instalado; a inferência ainda pode falhar por falta de GPU ou idioma."""
    del state, kwargs
    rapid_version = _version("rapidocr")
    spec = importlib.util.find_spec("rapidocr")
    default_dir = Path(spec.origin).parent / "models" if spec and spec.origin else Path("/")
    model_dir = Path(os.environ.get("RAPIDOCR_MODEL_DIR", str(default_dir)))
    models_present = all(
        (model_dir / name).is_file()
        for name in ("PP-OCRv6_det_small.onnx", "PP-OCRv6_rec_small.onnx")
    )
    tess_version = None
    if Path("/usr/bin/tesseract").is_file():
        try:
            result = subprocess.run(
                ["/usr/bin/tesseract", "--version"], capture_output=True, check=True, timeout=5
            )
            tess_version = result.stdout.decode().splitlines()[0]
        except (OSError, subprocess.SubprocessError, UnicodeError, IndexError):
            pass
    return {
        "device": get_settings().ocr_device,
        "engines": [
            {"name": "paddle", "available": paddle_available(), "version": _version("paddleocr")},
            {
                "name": "rapidocr",
                "available": bool(rapid_version and models_present),
                "version": rapid_version,
            },
            {"name": "tesseract", "available": tess_version is not None, "version": tess_version},
        ],
    }
