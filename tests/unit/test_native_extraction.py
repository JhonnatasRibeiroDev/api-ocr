"""Extração nativa contra PDFs REAIS: o extrator (subprocesso + PDFium) roda de verdade.

O ponto central é a geometria: a caixa de cada linha tem de cair onde a tinta aparece quando a
página é renderizada, em qualquer rotação ou recorte. Sem isso as coordenadas parecem plausíveis
e estão erradas (y invertido, rotação ignorada, origem do CropBox esquecida).
"""

import io
import math
import time
from pathlib import Path
from typing import cast

import pypdfium2 as pdfium
import pytest
from pypdf import PdfReader, PdfWriter

from app.domain.results import PageClass, PageStatus
from app.pipeline.extraction.runner import ExtractionFatal, Opened, extract
from tests.conftest import make_settings
from tests.factories import REAL_PDF, make_encrypted_pdf, make_pdf, make_png, make_tiff
from tests.pdfs import (
    Box,
    form_image_pdf,
    image_page_pdf,
    jpeg_bytes,
    text_pdf,
    vector_only_pdf,
)
from tests.pipeline_helpers import extract_bytes, extract_results

# A tinta é renderizada a 72 dpi (1 px = 1 pt) e fica em pixels inteiros; a caixa é analítica.
INK_TOLERANCE = 1.5


def render_ink(pdf_bytes: bytes) -> tuple[int, int, int, int]:
    """Caixa (x0, y0, x1, y1) da tinta escura da página renderizada, origem no topo esquerdo."""
    page = pdfium.PdfDocument(pdf_bytes)[0]
    gray = page.render(scale=1).to_pil().convert("L")
    box = gray.point(lambda v: 255 if v < 128 else 0).getbbox()
    assert box is not None, "a página renderizada ficou em branco"
    return cast("tuple[int, int, int, int]", box)


def assert_box_close(actual: Box, expected: Box, tolerance: float) -> None:
    for got, want, edge in zip(actual, expected, ("x0", "y0", "x1", "y1"), strict=True):
        assert abs(got - want) <= tolerance, (
            f"{edge}: {got} vs {want} (caixa {actual} vs {expected})"
        )


# ----------------------------------------------------------------------------- geometria
PAGE_CONFIGS = {
    "sem rotação": ({}, (612, 792)),
    "rotação 90": ({"rotate": 90}, (792, 612)),
    "rotação 180": ({"rotate": 180}, (612, 792)),
    "rotação 270": ({"rotate": 270}, (792, 612)),
    "MediaBox deslocado": ({"media": (10, 20, 622, 812)}, (612, 792)),
    "CropBox": ({"crop": (50, 50, 562, 742)}, (512, 692)),
    "rotação 90 + CropBox": ({"rotate": 90, "crop": (50, 50, 562, 742)}, (692, 512)),
}


@pytest.mark.parametrize(("label", "config"), PAGE_CONFIGS.items())
def test_line_box_lands_on_the_rendered_ink(
    tmp_path: Path, label: str, config: tuple[dict[str, object], tuple[int, int]]
) -> None:
    options, (width, height) = config
    pdf = text_pdf(**options)  # type: ignore[arg-type]
    (page,) = extract_bytes(pdf, tmp_path)

    assert (page.width, page.height) == (width, height), label
    (block,) = page.blocks
    assert block.text == "HELLO"
    assert_box_close(block.bbox, render_ink(pdf), INK_TOLERANCE)
    # Uma palavra só: a caixa da palavra é a da linha.
    assert block.words is not None
    assert [w.text for w in block.words] == ["HELLO"]
    assert_box_close(block.words[0].bbox, block.bbox, 0.05)


@pytest.mark.parametrize("rotate", [0, 90, 180, 270])
def test_rotation_is_reported_as_stored_in_the_file(tmp_path: Path, rotate: int) -> None:
    (page,) = extract_bytes(text_pdf(rotate=rotate), tmp_path)
    assert page.rotation == rotate


@pytest.mark.parametrize("layout", ["translated", "nested", "rotated"])
def test_image_inside_form_xobjects_is_placed_in_page_space(tmp_path: Path, layout: str) -> None:
    """Os limites de uma imagem dentro de um Form são locais a ele; as matrizes dos Forms têm de
    ser compostas, ou a região de OCR sai no canto da página."""
    pdf, expected = form_image_pdf(layout)
    (page,) = extract_bytes(pdf, tmp_path)
    assert len(page.ocr_regions) == 1
    assert_box_close(page.ocr_regions[0], expected, 0.5)


def make_real_rotated(tmp_path: Path, page_index: int, angle: int) -> bytes:
    reader = PdfReader(REAL_PDF)
    writer = PdfWriter()
    writer.add_page(reader.pages[page_index]).rotate(angle)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


@pytest.mark.parametrize("angle", [0, 90, 180, 270])
def test_real_page_lines_cover_the_ink_in_every_rotation(tmp_path: Path, angle: int) -> None:
    """Numa página real, com dezenas de linhas, a tinta do texto cai dentro das caixas."""
    pdf = make_real_rotated(tmp_path, 0, angle)
    (page,) = extract_bytes(pdf, tmp_path)
    assert page.classification is PageClass.DIGITAL

    gray = pdfium.PdfDocument(pdf)[0].render(scale=1).to_pil().convert("L")
    # O PDFium arredonda o tamanho renderizado para cima (595,28 pt -> 596 px).
    assert gray.size == (math.ceil(page.width), math.ceil(page.height))
    dark = gray.point(lambda v: 1 if v < 128 else 0)
    total_ink = dark.histogram()[1]
    inside = 0
    for block in page.blocks:
        x0, y0, x1, y1 = (round(v) for v in block.bbox)
        inside += dark.crop((x0, y0, x1 + 1, y1 + 1)).histogram()[1]
    # O que sobra fora das linhas é traço e moldura (vetores) e o logotipo.
    assert inside / total_ink > 0.85, f"só {inside / total_ink:.0%} da tinta está nas caixas"


def test_every_box_stays_inside_the_page(tmp_path: Path) -> None:
    for angle in (0, 90, 270):
        (page,) = extract_bytes(make_real_rotated(tmp_path, 0, angle), tmp_path)
        for block in page.blocks:
            x0, y0, x1, y1 = block.bbox
            assert -1 <= x0 < x1 <= page.width + 1, (angle, block.bbox)
            assert -1 <= y0 < y1 <= page.height + 1, (angle, block.bbox)


# ------------------------------------------------------------------- o documento real (misto)
def test_real_mixed_document_is_classified_page_by_page() -> None:
    p1, p2, p3 = extract_results(REAL_PDF, [1, 2, 3])

    assert (p1.classification, p1.status) == (PageClass.DIGITAL, PageStatus.EXTRACTED)
    assert p1.ocr_regions == []
    assert len(p1.blocks) > 50
    assert p1.blocks[0].text == "Presidente: Dep. Themistocles Filho"
    assert p1.signals.image_count == 0  # o logotipo é pequeno (< 1% da página)
    assert p1.signals.small_image_count == 1

    for scanned in (p2, p3):
        assert (scanned.classification, scanned.status) == (PageClass.SCANNED, PageStatus.NEEDS_OCR)
        assert scanned.signals.image_count == 2  # as duas colunas escaneadas
        assert scanned.signals.image_coverage > 0.5
        assert 0 < scanned.signals.native_chars < 200  # só o cabeçalho é texto nativo
        assert {w.code for w in scanned.warnings} == {"partial_native_text"}
        assert len(scanned.ocr_regions) == 2
        for x0, _, x1, _ in scanned.ocr_regions:
            assert 0 <= x0 < x1 <= scanned.width


def test_real_scanned_columns_are_where_the_images_are() -> None:
    """Comparação com o que o PDF desenha: as duas colunas, lado a lado, sem o logotipo."""
    _, p2, _ = extract_results(REAL_PDF, [1, 2, 3])
    left, right = sorted(p2.ocr_regions)
    assert_box_close(left, (41.36, 107.93, 291.14, 749.52), 0.1)
    assert_box_close(right, (303.88, 110.2, 554.26, 751.78), 0.1)


def test_real_document_text_has_no_invalid_glyphs_and_reading_order_follows_the_stream() -> None:
    (p1,) = extract_results(REAL_PDF, [1])
    assert p1.signals.invalid_chars == 0
    assert [b.order for b in p1.blocks] == list(range(len(p1.blocks)))
    assert len({b.id for b in p1.blocks}) == len(p1.blocks)
    assert all(b.id == f"p1-l{b.order}" for b in p1.blocks)
    assert "Piauí" in p1.text or "PIAUÍ" in p1.text.upper()


def test_each_page_of_the_real_document_alone_gives_the_same_class(tmp_path: Path) -> None:
    """Classificar não depende das outras páginas (nada de estado entre páginas)."""
    reader = PdfReader(REAL_PDF)
    expected = [PageClass.DIGITAL, PageClass.SCANNED, PageClass.SCANNED]
    for index, want in enumerate(expected):
        writer = PdfWriter()
        writer.add_page(reader.pages[index])
        buffer = io.BytesIO()
        writer.write(buffer)
        (page,) = extract_bytes(buffer.getvalue(), tmp_path)
        assert page.classification is want, f"página {index + 1}"


# ----------------------------------------------------------------------- outros tipos de página
def test_a_page_that_is_only_a_scan_needs_ocr_for_the_whole_page(tmp_path: Path) -> None:
    """Imagem renderizada de uma página real, sem camada de texto nenhuma."""
    rendered = pdfium.PdfDocument(REAL_PDF.read_bytes())[1].render(scale=100 / 72).to_pil()
    buffer = io.BytesIO()
    rendered.convert("RGB").save(buffer, "JPEG", quality=70)
    pdf = image_page_pdf(buffer.getvalue(), rendered.size, page=(595.28, 841.89))

    (page,) = extract_bytes(pdf, tmp_path)

    assert (page.classification, page.status) == (PageClass.SCANNED, PageStatus.NEEDS_OCR)
    assert page.signals.native_chars == 0
    assert page.text == ""
    assert page.blocks == []
    assert len(page.ocr_regions) == 1
    assert_box_close(page.ocr_regions[0], (0, 0, 595.28, 841.89), 0.1)
    assert page.signals.image_coverage > 0.99


def test_invisible_text_over_a_scan_is_a_third_party_ocr_layer(tmp_path: Path) -> None:
    pdf = image_page_pdf(
        jpeg_bytes(100, 140),
        (100, 140),
        page=(612, 792),
        invisible_text="Texto reconhecido por um OCR anterior",
    )
    (page,) = extract_bytes(pdf, tmp_path)

    assert page.text == "Texto reconhecido por um OCR anterior"
    assert page.signals.invisible_chars == len("TextoreconhecidoporumOCRanterior")
    assert (page.classification, page.status) == (PageClass.DIGITAL, PageStatus.EXTRACTED)
    assert [w.code for w in page.warnings] == ["third_party_ocr_layer"]
    assert page.ocr_regions == []


def test_blank_page_is_empty(tmp_path: Path) -> None:
    (page,) = extract_bytes(make_pdf(), tmp_path)
    assert (page.classification, page.status) == (PageClass.EMPTY, PageStatus.EMPTY)
    assert page.text == ""
    assert page.ocr_regions == []
    assert page.warnings == []


def test_vector_only_page_is_unknown_and_flagged(tmp_path: Path) -> None:
    """Texto em curvas parece vazio, mas não está: não pode ser dado como página vazia."""
    (page,) = extract_bytes(vector_only_pdf(80), tmp_path)
    assert (page.classification, page.status) == (PageClass.UNKNOWN, PageStatus.NEEDS_OCR)
    assert page.signals.path_count >= 80
    assert [w.code for w in page.warnings] == ["vector_only_content"]
    assert page.ocr_regions == [(0.0, 0.0, 612.0, 792.0)]  # sem saber onde: a página inteira


def test_text_beyond_the_page_limit_is_cut_and_reported(tmp_path: Path) -> None:
    pdf = text_pdf("x" * 1500, font_size=2, origin=(10, 700))
    (page,) = extract_bytes(pdf, tmp_path, extractor_max_page_chars=1000)
    assert "text_truncated" in {w.code for w in page.warnings}
    assert page.signals.native_chars <= 1000


# ----------------------------------------------------------------------------- imagens
def test_png_is_one_page_of_pixels_that_needs_ocr(tmp_path: Path) -> None:
    (page,) = extract_bytes(make_png(200, 100), tmp_path, name="a.png", kind="image")
    assert (page.unit, page.width, page.height) == ("px", 200, 100)
    assert (page.classification, page.status) == (PageClass.SCANNED, PageStatus.NEEDS_OCR)
    assert page.ocr_regions == [(0.0, 0.0, 200.0, 100.0)]
    assert page.engines[0].name == "pillow"


def test_multi_frame_tiff_has_one_page_per_frame(tmp_path: Path) -> None:
    pages = extract_bytes(
        make_tiff(30, 20, frames=3), tmp_path, [1, 2, 3], name="a.tif", kind="image"
    )
    assert [p.page for p in pages] == [1, 2, 3]
    assert all((p.width, p.height) == (30, 20) for p in pages)


# --------------------------------------------------------------------------------- falhas
def test_encrypted_pdf_is_fatal_with_its_own_code(tmp_path: Path) -> None:
    path = tmp_path / "cifrado.pdf"
    path.write_bytes(make_encrypted_pdf())
    with pytest.raises(ExtractionFatal) as exc:
        extract_results(path)
    assert exc.value.code == "encrypted_pdf"


def test_corrupt_file_is_fatal_not_a_crash(tmp_path: Path) -> None:
    path = tmp_path / "lixo.pdf"
    path.write_bytes(b"%PDF-1.4\nisto nao e um pdf de verdade\n")
    with pytest.raises(ExtractionFatal) as exc:
        extract_results(path)
    assert exc.value.code == "invalid_file"


def test_page_beyond_the_end_fails_alone_without_stopping_the_others(tmp_path: Path) -> None:
    pages = extract_bytes(text_pdf(), tmp_path, [1, 2])
    assert [(p.page, p.status) for p in pages] == [
        (1, PageStatus.EXTRACTED),
        (2, PageStatus.FAILED),
    ]
    assert pages[1].error is not None
    assert pages[1].error.code == "page_out_of_range"
    assert pages[1].classification is PageClass.UNKNOWN


def test_extractor_cannot_write_files(tmp_path: Path) -> None:
    """O subprocesso roda com RLIMIT_FSIZE=0: ler um PDF nunca deixa arquivo para trás."""
    before = {p.name for p in tmp_path.iterdir()}
    extract_bytes(text_pdf(), tmp_path)
    after = {p.name for p in tmp_path.iterdir()}
    assert after - before == {"arquivo.pdf"}


def test_only_the_requested_pages_are_extracted(tmp_path: Path) -> None:
    pages = extract_results(REAL_PDF, [3])
    assert [p.page for p in pages] == [3]


def test_extract_is_a_generator_that_can_be_used_directly(tmp_path: Path) -> None:
    """Contrato público do runner: `extract` é um gerador, e fechá-lo encerra o subprocesso."""
    path = tmp_path / "a.pdf"
    path.write_bytes(text_pdf())
    generator = extract(path, "pdf", [1], make_settings(), deadline=time.monotonic() + 60)
    first = next(generator)
    assert isinstance(first, Opened)
    generator.close()
