from __future__ import annotations

import hashlib
import io
from pathlib import Path

import pypdfium2 as pdfium
import pytest
from PIL import Image

from scripts.identify_ocr_candidates import (
    GRID_SIZE,
    IMAGE_COVERAGE_MIN,
    PARTIAL_IMAGE_COVERAGE_MIN,
    USEFUL_CHARS_MAX,
    analyze_pdf_bytes,
    classify,
    scan_root,
    strip_masthead,
    summarize,
    useful_char_count,
)
from tests.extract.test_pdf_engine import make_pdf

REPO_ROOT = Path(__file__).resolve().parents[2]
BLOBS = REPO_ROOT / "data" / "study-g1" / "blobs"

# Pages confirmed by visual inspection in docs/research/g1-revisao-ia-16-30.md.
KNOWN_SCANNED_PAGES = [
    ("4294651648ee84a5434ed3e19ed92e80a974b8bf6d1ed36f3631d9f594c72e7a", 2),
    ("7032ade7e30f2932cc18c467db65c8dff6c12e7679f8f58f7890f3adf44275c7", 3),
    ("bd8129e7949509766693c63e22740f31451afbf0587efecb87bfb444c48f996e", 5),
    ("835203ddd4c610d33f499fce7a3e84e99aa54fde4a860b399cef4476ddf59792", 2),
    ("60b5c3562ec0a1a4319bbff1ce8fafd846701e19828e1156cc96907a6020491e", 4),
    ("76d2e18fd5038d0c6b59cfb463a151529b0d3620ff73ea3269c6abd98933a02d", 6),
]
# Text pages from the same review whose body is in the text layer.
KNOWN_TEXT_PAGES = [
    ("26e60f785e288adff265009e9729fff1b1c2748b35650c50e237be6fa3347f4e", 38),
    ("0e53945f31cf4d833e26201060d341baf508fdfd319c6958c4ce469b4be08ce8", 2),
    ("c3b60602149d0d27958acb42e6ed2421155ab05192e590777cd9d9b5640b11d2", 1),
]


def _pdf_bytes(build) -> bytes:
    document = pdfium.PdfDocument.new()
    build(document)
    buffer = io.BytesIO()
    document.save(buffer)
    document.close()
    return buffer.getvalue()


def _image_only_page(document) -> None:
    page = document.new_page(612, 792)
    image = pdfium.PdfImage.new(document)
    image.set_bitmap(pdfium.PdfBitmap.from_pil(Image.new("RGB", (120, 160), "white")))
    image.set_matrix(pdfium.PdfMatrix(612, 0, 0, 792, 0, 0))
    page.insert_obj(image)
    page.gen_content()
    page.close()


def _blank_page(document) -> None:
    page = document.new_page(612, 792)
    page.gen_content()
    page.close()


def _locate(sha: str) -> Path | None:
    matches = sorted(BLOBS.glob(f"*/*/*/{sha}.pdf"))
    return matches[0] if matches else None


def _locate_prefix(prefix: str) -> Path | None:
    matches = sorted(BLOBS.glob(f"*/*/*/{prefix}*.pdf"))
    return matches[0] if matches else None


def test_masthead_is_not_body_text_and_section_banner_counts_as_text_only_once():
    masthead = "2 Diário da Assembleia ESTADO DO PIAUÍ PODER LEGISLATIVO ANO IX - N° 099 - Teresina(PI), 29 de maio de 2017"
    assert useful_char_count(masthead) == 0
    assert "Diário" not in strip_masthead(masthead)
    assert useful_char_count("LICITAÇÕES E CONTRATOS") == len("LICITAÇÕESECONTRATOS")


@pytest.mark.parametrize(
    ("useful", "coverage", "expected"),
    [
        (0, 0.0, "no_text"),
        (20, 0.0, "sparse_text"),
        (USEFUL_CHARS_MAX, 0.0, "text_layer"),
        (USEFUL_CHARS_MAX - 1, IMAGE_COVERAGE_MIN - 0.01, "partial_image_review"),
        (USEFUL_CHARS_MAX - 1, IMAGE_COVERAGE_MIN, "ocr_candidate"),
        (20, 0.9, "ocr_candidate"),
        (USEFUL_CHARS_MAX, 0.9, "mixed_image_text_review"),
        (37, 0.374, "partial_image_review"),
        (0, 0.20, "partial_image_review"),
        (0, 0.199, "no_text"),
        (USEFUL_CHARS_MAX, 0.2, "mixed_image_text_review"),
        (USEFUL_CHARS_MAX, 0.199, "text_layer"),
    ],
)
def test_classification_thresholds(useful, coverage, expected):
    assert classify(useful, coverage) == expected


def test_image_only_page_with_no_text_is_an_ocr_candidate():
    [features] = analyze_pdf_bytes(_pdf_bytes(_image_only_page))
    assert features.useful_chars == 0
    assert features.image_coverage > 0.95
    assert features.category == "ocr_candidate"


def test_long_text_page_is_text_layer_and_blank_page_is_no_text():
    long_text = " ".join(["Publicação de ato administrativo com texto suficiente"] * 12)
    [text_page] = analyze_pdf_bytes(make_pdf([long_text]))
    assert text_page.useful_chars >= USEFUL_CHARS_MAX
    assert text_page.image_coverage == 0
    assert text_page.category == "text_layer"

    [blank] = analyze_pdf_bytes(_pdf_bytes(_blank_page))
    assert blank.useful_chars == 0
    assert blank.category == "no_text"


def test_coverage_counts_grid_cells_once_and_clips_outside_the_page():
    from scripts.identify_ocr_candidates import _covered_cells

    full = set(_covered_cells((-50, -50, 700, 900), 612, 792))
    assert len(full) == GRID_SIZE * GRID_SIZE
    assert list(_covered_cells((10, 10, 10, 20), 612, 792)) == []
    assert list(_covered_cells((900, 900, 1000, 1000), 612, 792)) == []


def test_scan_root_reports_hash_mismatch_without_analyzing_the_file(tmp_path: Path):
    edition = tmp_path / "alepi" / "2020" / "n-001-20200101-d0"
    edition.mkdir(parents=True)
    data = _pdf_bytes(_blank_page)
    (edition / ("0" * 64 + ".pdf")).write_bytes(data)
    real = edition / (hashlib.sha256(data).hexdigest() + ".pdf")
    real.write_bytes(data)

    scan = scan_root(tmp_path)
    assert scan["pdf_count"] == 2
    assert len(scan["files"]) == 1
    assert scan["failures"] == [
        {
            "edition_dir": "n-001-20200101-d0",
            "sha256_prefix": "000000000000",
            "error": "sha256_mismatch",
        }
    ]


def test_summary_lists_only_candidates_with_counts_and_no_text(tmp_path: Path):
    edition = tmp_path / "alepi" / "2025" / "n-010-20250101-d0"
    edition.mkdir(parents=True)
    data = _pdf_bytes(_image_only_page)
    sha = hashlib.sha256(data).hexdigest()
    (edition / f"{sha}.pdf").write_bytes(data)

    summary = summarize(scan_root(tmp_path))
    assert summary["pdf_files_scanned"] == 1
    assert summary["ocr_candidate_pages"] == 1
    assert summary["ocr_candidate_editions"] == 1
    assert summary["ocr_candidates"][0]["sha256_prefix"] == sha[:12]
    assert summary["ocr_candidates"][0]["page_number"] == 1


@pytest.mark.parametrize(("sha", "page"), KNOWN_SCANNED_PAGES)
def test_known_scanned_pages_are_candidates_in_real_snapshot(sha: str, page: int):
    path = _locate(sha)
    if path is None:
        pytest.skip("snapshot local ausente")
    features = analyze_pdf_bytes(path.read_bytes())[page - 1]
    assert features.category == "ocr_candidate"
    assert features.image_coverage >= IMAGE_COVERAGE_MIN


@pytest.mark.parametrize(("sha", "page"), KNOWN_TEXT_PAGES)
def test_text_pages_are_not_candidates_in_real_snapshot(sha: str, page: int):
    path = _locate(sha)
    if path is None:
        pytest.skip("snapshot local ausente")
    features = analyze_pdf_bytes(path.read_bytes())[page - 1]
    assert features.category != "ocr_candidate"
    assert features.useful_chars >= USEFUL_CHARS_MAX


@pytest.mark.parametrize(
    ("sha", "page"),
    [
        # 2013 n-115 p11: scanned portaria with partial image cover (review, not OCR-confirmed).
        ("9afbbeac3acc", 11),
    ],
)
def test_partial_scanned_page_is_review_not_candidate_in_real_snapshot(sha: str, page: int):
    path = _locate_prefix(sha)
    if path is None:
        pytest.skip("snapshot local ausente")
    features = analyze_pdf_bytes(path.read_bytes())[page - 1]
    assert features.category == "partial_image_review"
    assert features.image_coverage >= PARTIAL_IMAGE_COVERAGE_MIN
    assert features.image_coverage < IMAGE_COVERAGE_MIN


@pytest.mark.parametrize(
    ("sha", "page"),
    [
        # Typed news body plus a scanned extract block: mixed case, review.
        ("f0f6ce2a6f00", 2),
        ("04e640f58a5d", 2),
    ],
)
def test_mixed_typed_and_scanned_pages_are_review_in_real_snapshot(sha: str, page: int):
    path = _locate_prefix(sha)
    if path is None:
        pytest.skip("snapshot local ausente")
    features = analyze_pdf_bytes(path.read_bytes())[page - 1]
    assert features.category == "mixed_image_text_review"
    assert features.useful_chars >= USEFUL_CHARS_MAX
    assert features.image_coverage >= PARTIAL_IMAGE_COVERAGE_MIN


def test_full_snapshot_keeps_all_candidates_and_routes_partials_to_review():
    if not BLOBS.exists():
        pytest.skip("snapshot local ausente")
    summary = summarize(scan_root(BLOBS))
    assert summary["failures"] == []
    # Regression: the review categories must not remove or downgrade existing candidates.
    assert summary["ocr_candidate_pages"] == 324
    assert summary["category_counts"].get("partial_image_review", 0) == 1
    assert summary["category_counts"].get("mixed_image_text_review", 0) == 24
    assert summary["review_pages"] == 25
    assert sum(summary["category_counts"].values()) == summary["pages_total"] == 549
