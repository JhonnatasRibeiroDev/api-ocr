"""Adaptador do executável Tesseract; dados entram e saem por pipes, sem shell."""

import csv
import io
import subprocess
from collections import defaultdict
from dataclasses import dataclass, field

from app.domain.results import EngineRef
from app.pipeline.ocr.base import OCREngine, OCRLine


@dataclass
class _Line:
    words: list[str] = field(default_factory=list)
    boxes: list[tuple[int, int, int, int]] = field(default_factory=list)
    confidences: list[float] = field(default_factory=list)


class TesseractEngine(OCREngine):
    def info(self) -> EngineRef:
        result = subprocess.run(
            ["/usr/bin/tesseract", "--version"], capture_output=True, check=True, timeout=10
        )
        return EngineRef(name="tesseract", version=result.stdout.decode().splitlines()[0])

    def recognize(
        self, image: bytes, language: str, timeout: float, *, sensitive: bool = False
    ) -> list[OCRLine]:
        result = subprocess.run(  # noqa: S603
            ["/usr/bin/tesseract", "stdin", "stdout", "-l", language, "tsv"],
            input=image,
            capture_output=True,
            check=True,
            timeout=timeout,
        )
        lines: dict[tuple[str, ...], _Line] = defaultdict(_Line)
        reader = csv.DictReader(io.StringIO(result.stdout.decode("utf-8")), delimiter="\t")
        for row in reader:
            if row["level"] != "5" or not row["text"].strip():
                continue
            key = tuple(row[name] for name in ("page_num", "block_num", "par_num", "line_num"))
            line = lines[key]
            x, y, w, h = (int(row[name]) for name in ("left", "top", "width", "height"))
            line.words.append(row["text"])
            line.boxes.append((x, y, x + w, y + h))
            confidence = float(row["conf"])
            if confidence >= 0:
                line.confidences.append(confidence / 100)
        return [
            OCRLine(
                text=" ".join(line.words),
                bbox=(
                    float(min(box[0] for box in line.boxes)),
                    float(min(box[1] for box in line.boxes)),
                    float(max(box[2] for box in line.boxes)),
                    float(max(box[3] for box in line.boxes)),
                ),
                confidence=(sum(line.confidences) / len(line.confidences))
                if line.confidences
                else None,
            )
            for line in lines.values()
        ]
