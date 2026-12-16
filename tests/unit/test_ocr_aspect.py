"""A correção usa apenas metadados confiáveis da imagem que corresponde à região."""

import time
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter

from app.pipeline.extraction.assemble import build_page_result
from app.pipeline.extraction.runner import Opened, RawPage, extract
from app.pipeline.ocr.aspect import correction_for_region
from tests.conftest import make_settings
from tests.factories import REAL_PDF


def test_correction_restores_original_pixel_proportions() -> None:
    region = (41.36, 107.93, 291.14, 749.52)
    raw = {"images": [region], "image_pixels": [[997, 780]]}
    scale_x, scale_y = correction_for_region(region, raw)
    assert scale_x == pytest.approx(3.283, abs=0.01)
    assert scale_y == 1


def test_correction_preserves_square_pixels_and_merged_regions() -> None:
    image = (0.0, 0.0, 100.0, 100.0)
    assert correction_for_region(image, {"images": [image], "image_pixels": [[300, 300]]}) == (
        1.0,
        1.0,
    )
    raw = {"images": [image, (100, 0, 200, 100)], "image_pixels": [[600, 100], [600, 100]]}
    assert correction_for_region((0.0, 0.0, 200.0, 100.0), raw) == (1.0, 1.0)


def test_correction_rejects_ambiguous_or_missing_metadata() -> None:
    image = (0.0, 0.0, 100.0, 100.0)
    assert correction_for_region(image, {"images": [image], "image_pixels": [None]}) == (1, 1)
    raw = {"images": [image, image], "image_pixels": [[300, 100], [300, 100]]}
    assert correction_for_region(image, raw) == (1, 1)


def test_vertical_correction_and_scale_limit() -> None:
    image = (0.0, 0.0, 100.0, 100.0)
    assert correction_for_region(image, {"images": [image], "image_pixels": [[100, 1000]]}) == (
        1.0,
        4.0,
    )


@pytest.mark.parametrize("angle", [0, 90, 180, 270])
def test_real_pdf_proportions_follow_page_rotation(tmp_path: Path, angle: int) -> None:
    reader = PdfReader(REAL_PDF)
    writer = PdfWriter()
    writer.add_page(reader.pages[1]).rotate(angle)
    path = tmp_path / "rotated.pdf"
    with path.open("wb") as output:
        writer.write(output)
    native = None
    checked = False
    for event in extract(path, "pdf", [1], make_settings(), deadline=time.monotonic() + 30):
        if isinstance(event, Opened):
            native = event.engine
        if isinstance(event, RawPage):
            assert native is not None
            page = build_page_result(event.data, native)
            assert len(page.ocr_regions) == 2
            for region in page.ocr_regions:
                x, y = correction_for_region(region, event.data)
                if angle in (90, 270):
                    assert x == 1
                    assert 3.2 < y < 3.5
                else:
                    assert y == 1
                    assert 3.2 < x < 3.5
            checked = True
    assert checked
