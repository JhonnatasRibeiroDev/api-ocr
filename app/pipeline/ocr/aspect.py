"""Identifica imagens PDF comprimidas sem alterar as coordenadas da página."""

from typing import Any

from app.domain.results import BBox


def correction_for_region(region: BBox, raw: dict[str, Any] | None) -> tuple[float, float]:
    """Restaura a proporção intrínseca somente para uma região de uma imagem identificável.

    Regiões fundidas, imagens sobrepostas e imagens com rotação oblíqua ficam inalteradas.
    """
    if not raw:
        return 1.0, 1.0
    candidates: list[tuple[BBox, list[int]]] = []
    region_area = (region[2] - region[0]) * (region[3] - region[1])
    if region_area <= 0:
        return 1.0, 1.0
    image_pixels = raw.get("image_pixels", [])
    overlapping = 0
    for index, bounds in enumerate(raw.get("images", [])):
        x0, y0, x1, y1 = (float(value) for value in bounds)
        width, height = x1 - x0, y1 - y0
        intersection = max(0.0, min(region[2], x1) - max(region[0], x0)) * max(
            0.0, min(region[3], y1) - max(region[1], y0)
        )
        if intersection / region_area >= 0.05:
            overlapping += 1
        pixels = image_pixels[index] if index < len(image_pixels) else None
        if pixels is None or len(pixels) != 2 or min(pixels) <= 0:
            continue
        if (
            width > 0
            and height > 0
            and (intersection / (width * height) >= 0.95 and intersection / region_area >= 0.95)
        ):
            candidates.append(((x0, y0, x1, y1), pixels))
    if len(candidates) != 1 or overlapping != 1:
        return 1.0, 1.0
    (x0, y0, x1, y1), (pixel_width, pixel_height) = candidates[0]
    ratio = (pixel_width / pixel_height) / ((x1 - x0) / (y1 - y0))
    if ratio >= 1.5:
        return min(ratio, 4.0), 1.0
    if ratio <= 1 / 1.5:
        return 1.0, min(1 / ratio, 4.0)
    return 1.0, 1.0
