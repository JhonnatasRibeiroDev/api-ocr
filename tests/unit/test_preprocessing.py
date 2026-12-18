"""Pré-processamento OpenCV real e volta ao espaço original das caixas."""

import io
import math

import pytest
from PIL import Image, ImageDraw

pytest.importorskip("cv2")

from app.pipeline.preprocessing.image import PreparedImage, prepare_image


def test_deskew_finds_small_rotation_and_produces_binary_image() -> None:
    image = Image.new("L", (1000, 700), 255)
    draw = ImageDraw.Draw(image)
    for top in range(100, 600, 50):
        draw.line((100, top, 900, top + 35), fill=0, width=3)
    data = io.BytesIO()
    image.save(data, format="PNG")

    prepared = prepare_image(data.getvalue())
    assert 1.0 < prepared.angle < 4.0
    with Image.open(io.BytesIO(prepared.png)) as output:
        assert output.width > 1000
        assert output.height > 700
        assert set(output.get_flattened_data()).issubset({0, 255})


def test_inverse_mapping_encloses_the_rotated_box() -> None:
    angle = math.radians(5)
    c, s = math.cos(angle), math.sin(angle)
    prepared = PreparedImage(b"", (c, -s, 0.0, s, c, 0.0), 1000, 1000, 5)
    box = prepared.original_box((100, 100, 200, 150))
    for x, y in ((100, 100), (200, 100), (200, 150), (100, 150)):
        px, py = c * x - s * y, s * x + c * y
        assert box[0] <= px <= box[2]
        assert box[1] <= py <= box[3]


def test_aspect_correction_maps_boxes_to_original_pixels() -> None:
    image = Image.new("L", (300, 200), 255)
    data = io.BytesIO()
    image.save(data, format="PNG")

    prepared = prepare_image(data.getvalue(), scale_x=3.0)
    with Image.open(io.BytesIO(prepared.png)) as output:
        assert output.size == (900, 200)
    assert prepared.original_box((150, 50, 300, 100)) == pytest.approx((50, 50, 100, 100))


def test_aspect_correction_respects_pixel_budget() -> None:
    image = Image.new("L", (300, 200), 255)
    data = io.BytesIO()
    image.save(data, format="PNG")
    prepared = prepare_image(data.getvalue(), scale_x=3.0, max_pixels=100_000)
    with Image.open(io.BytesIO(prepared.png)) as output:
        assert output.size == (300, 200)


def test_grayscale_path_preserves_scan_tones_for_recognition() -> None:
    image = Image.new("L", (100, 80), 255)
    ImageDraw.Draw(image).line((10, 40, 90, 40), fill=128, width=2)
    data = io.BytesIO()
    image.save(data, format="PNG")

    prepared = prepare_image(data.getvalue(), binarize=False)
    with Image.open(io.BytesIO(prepared.png)) as output:
        assert 128 in set(output.get_flattened_data())
