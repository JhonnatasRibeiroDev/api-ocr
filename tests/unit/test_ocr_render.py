"""Rasterização real de PDF e imagens, sem carregar modelos no processo da API."""

import io
from pathlib import Path

import pytest
from PIL import Image

from app.domain.results import EngineRef
from app.pipeline.extraction.assemble import build_page_result
from app.pipeline.ocr.render import render_region
from tests.pipeline_helpers import raw_page


def test_image_region_is_rendered_in_page_coordinates(tmp_path: Path) -> None:
    path = tmp_path / "image.png"
    Image.new("RGB", (200, 100), "white").save(path)
    raw = raw_page(page=1, width=200, height=100, images=[[0, 0, 200, 100]])
    raw["unit"] = "px"
    page = build_page_result(raw, EngineRef(name="pillow", version="test"))
    data = render_region(
        path,
        "image",
        page,
        (20, 10, 120, 60),
        dpi=300,
        memory_mb=512,
        max_pixels=100_000,
        timeout=10,
    )
    with Image.open(io.BytesIO(data)) as image:
        assert image.size == (100, 50)


def test_render_rejects_image_above_pixel_limit(tmp_path: Path) -> None:
    path = tmp_path / "image.png"
    Image.new("RGB", (200, 100), "white").save(path)
    raw = raw_page(page=1, width=200, height=100, images=[[0, 0, 200, 100]])
    raw["unit"] = "px"
    page = build_page_result(raw, EngineRef(name="pillow", version="test"))
    import subprocess

    with pytest.raises(subprocess.CalledProcessError):
        render_region(
            path,
            "image",
            page,
            (0, 0, 200, 100),
            dpi=300,
            memory_mb=512,
            max_pixels=1000,
            timeout=10,
        )
