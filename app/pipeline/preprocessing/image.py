"""Pré-processa raster para OCR e conserva a transformação de coordenadas.

O deskew é limitado a ângulos pequenos sustentados por várias linhas. As caixas retornadas pelo
OCR são remapeadas pela inversa da rotação antes de serem convertidas para a unidade da página.
"""

import math
from dataclasses import dataclass
from statistics import median
from typing import Any

from app.domain.results import BBox


@dataclass(frozen=True)
class PreparedImage:
    png: bytes
    inverse: tuple[float, float, float, float, float, float]
    width: int
    height: int
    angle: float

    def original_box(self, box: BBox) -> BBox:
        a, b, c, d, e, f = self.inverse
        x0, y0, x1, y1 = box
        points = [
            (a * x + b * y + c, d * x + e * y + f)
            for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
        ]
        return (
            min(float(self.width), max(0.0, min(x for x, _ in points))),
            min(float(self.height), max(0.0, min(y for _, y in points))),
            min(float(self.width), max(0.0, max(x for x, _ in points))),
            min(float(self.height), max(0.0, max(y for _, y in points))),
        )


def _skew_angle(cv2: Any, binary: Any, width: int) -> float:
    # Dilatação horizontal conecta letras da mesma linha antes da detecção de segmentos.
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(8, width // 100), 1))
    lines_image = cv2.dilate(255 - binary, kernel, iterations=1)
    segments = cv2.HoughLinesP(
        lines_image,
        1,
        math.pi / 1800,
        threshold=50,
        minLineLength=max(80, width // 12),
        maxLineGap=15,
    )
    if segments is None:
        return 0.0
    angles: list[float] = []
    for segment in segments:
        x0, y0, x1, y1 = (int(v) for v in segment[0])
        angle = math.degrees(math.atan2(y1 - y0, x1 - x0))
        if -5 <= angle <= 5:
            angles.append(angle)
    if len(angles) < 3:
        return 0.0
    angle = median(angles)
    return angle if abs(angle) >= 0.15 else 0.0


def prepare_image(
    png: bytes,
    *,
    scale_x: float = 1.0,
    scale_y: float = 1.0,
    max_pixels: int = 40_000_000,
    binarize: bool = True,
) -> PreparedImage:
    # Imports locais mantêm OpenCV e NumPy fora do processo HTTP.
    import cv2
    import numpy as np

    source = cv2.imdecode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
    if source is None:
        raise ValueError("Imagem inválida para pré-processamento")
    original_height, original_width = source.shape
    if scale_x < 1 or scale_y < 1:
        raise ValueError("A correção de proporção não pode reduzir a imagem")
    target_width = round(original_width * scale_x)
    target_height = round(original_height * scale_y)
    if target_width * target_height > max_pixels:
        # Não aumenta uma imagem se isso exceder o limite de memória configurado.
        target_width, target_height = original_width, original_height
    if (target_width, target_height) != (original_width, original_height):
        source = cv2.resize(source, (target_width, target_height), interpolation=cv2.INTER_CUBIC)
    height, width = source.shape
    actual_x, actual_y = width / original_width, height / original_height
    denoised = cv2.medianBlur(source, 3)
    _, binary = cv2.threshold(denoised, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    angle = _skew_angle(cv2, binary, width)
    prepared = binary if binarize else source
    if angle:
        matrix = cv2.getRotationMatrix2D((width / 2, height / 2), angle, 1.0)
        cosine, sine = abs(matrix[0, 0]), abs(matrix[0, 1])
        rotated_width = math.ceil(width * cosine + height * sine)
        rotated_height = math.ceil(height * cosine + width * sine)
        matrix[0, 2] += (rotated_width - width) / 2
        matrix[1, 2] += (rotated_height - height) / 2
        prepared = cv2.warpAffine(
            prepared,
            matrix,
            (rotated_width, rotated_height),
            flags=cv2.INTER_NEAREST if binarize else cv2.INTER_CUBIC,
            borderValue=(255, 255, 255, 255),
        )
        inverse_matrix = cv2.invertAffineTransform(matrix)
        inverse = tuple(
            float(value) / (actual_x if i == 0 else actual_y)
            for i, row in enumerate(inverse_matrix)
            for value in row
        )
    else:
        inverse = (1.0 / actual_x, 0.0, 0.0, 0.0, 1.0 / actual_y, 0.0)
    success, encoded = cv2.imencode(".png", prepared)
    if not success:
        raise ValueError("Não foi possível codificar a imagem pré-processada")
    return PreparedImage(
        png=encoded.tobytes(),
        inverse=inverse,
        width=int(original_width),
        height=int(original_height),
        angle=angle,
    )
