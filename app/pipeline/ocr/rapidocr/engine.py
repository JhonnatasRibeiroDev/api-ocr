"""RapidOCR em subprocesso: modelos reutilizados entre páginas e encerrados ao fim do job."""

import base64
import importlib.metadata
import json
import os
import select
import subprocess
import sys
import time
from pathlib import Path

from app.domain.results import EngineRef
from app.pipeline.extraction.runner import _LineReader
from app.pipeline.ocr.base import OCREngine, OCRLine

_SCRIPT = Path(__file__).with_name("child.py")


class RapidEngine(OCREngine):
    def __init__(self, device: str, *, script: Path = _SCRIPT) -> None:
        self.device = device
        self.script = script
        self.process: subprocess.Popen[bytes] | None = None
        self.reader: _LineReader | None = None

    def info(self) -> EngineRef:
        return EngineRef(name="rapidocr", version=importlib.metadata.version("rapidocr"))

    def validate_language(self, language: str) -> None:
        if language not in {"por", "eng", "por+eng", "eng+por"}:
            raise ValueError("Idioma não suportado pelo modelo RapidOCR fornecido")

    def recognize(
        self, image: bytes, language: str, timeout: float, *, sensitive: bool = False
    ) -> list[OCRLine]:
        self.validate_language(language)
        if self.process is None:
            self.process = subprocess.Popen(  # noqa: S603
                [sys.executable, "-I", "-B", str(self.script), self.device],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=None if os.environ.get("OCR_DEBUG") == "1" else subprocess.DEVNULL,
                close_fds=True,
            )
            assert self.process.stdout is not None  # noqa: S101
            self.reader = _LineReader(self.process.stdout.fileno())
        assert self.process.stdin is not None  # noqa: S101
        assert self.reader is not None  # noqa: S101
        deadline = time.monotonic() + timeout
        payload = (
            json.dumps({"image": base64.b64encode(image).decode("ascii"), "sensitive": sensitive})
            .encode()
            + b"\n"
        )
        fd = self.process.stdin.fileno()
        os.set_blocking(fd, False)
        sent = 0
        try:
            while sent < len(payload):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("OCR timeout")
                _, ready, _ = select.select([], [fd], [], min(remaining, 1.0))
                if ready:
                    sent += os.write(fd, memoryview(payload)[sent : sent + 65536])
                elif self.process.poll() is not None:
                    raise RuntimeError("Processo OCR terminou")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("OCR timeout")
            line = self.reader.read_line(remaining, lambda: None)
            if line is None:
                raise RuntimeError("Processo OCR terminou")
            data = json.loads(line)
            return [
                OCRLine(
                    text=item["text"],
                    bbox=tuple(item["bbox"]),
                    confidence=item["confidence"],
                )
                for item in data["lines"]
            ]
        except Exception:
            self.close()
            raise

    def close(self) -> None:
        if self.process is not None:
            self.process.kill()
            self.process.wait(timeout=10)
            if self.process.stdin is not None:
                self.process.stdin.close()
            if self.process.stdout is not None:
                self.process.stdout.close()
        self.process = None
        self.reader = None
