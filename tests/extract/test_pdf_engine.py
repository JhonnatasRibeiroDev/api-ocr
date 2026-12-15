from pathlib import Path

import pytest

from app.modules.extract.parsing import (
    PdfClosedError,
    PdfEngine,
    PdfLimitError,
    PdfOpenError,
    PdfPageIndexError,
    Pypdfium2Engine,
)

REAL_PDF = Path(__file__).resolve().parents[3] / "pdf-diario-oficial.pdf"


def make_pdf(page_texts: list[str]) -> bytes:
    """Build a small text PDF with explicit xref offsets for deterministic tests."""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids ["
        + b" ".join(f"{3 + 3 * index} 0 R".encode() for index in range(len(page_texts)))
        + f"] /Count {len(page_texts)} >>".encode(),
    ]
    for index, text in enumerate(page_texts):
        page_id = 3 + 3 * index
        content_id = page_id + 1
        font_id = page_id + 2
        escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("latin-1")
        objects.extend(
            [
                (
                    f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                    f"/Resources << /Font << /F1 {font_id} 0 R >> >> "
                    f"/Contents {content_id} 0 R >>"
                ).encode(),
                f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream",
                b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            ]
        )

    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for object_number, body in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf.extend(f"{object_number} 0 obj\n".encode())
        pdf.extend(body)
        pdf.extend(b"\nendobj\n")
    xref_offset = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n".encode())
    pdf.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode())
    pdf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_offset}\n%%EOF\n".encode()
    )
    return bytes(pdf)


def test_real_reference_pdf_has_eleven_pages_and_extractable_text():
    assert REAL_PDF.is_file(), f"PDF de referência não encontrado: {REAL_PDF}"
    with Pypdfium2Engine(REAL_PDF.read_bytes()) as engine:
        assert isinstance(engine, PdfEngine)
        assert engine.page_count == 11
        texts = [engine.page_text(index) for index in range(engine.page_count)]
        assert all(text.strip() for text in texts)
        assert "Diário da Assembleia" in texts[0]


def test_synthetic_pdf_supports_zero_based_page_text_and_count():
    pdf = make_pdf(["Synthetic page one", "Synthetic page two"])
    with Pypdfium2Engine(memoryview(pdf)) as engine:
        assert engine.page_count == 2
        assert "Synthetic page one" in engine.page_text(0)
        assert "Synthetic page two" in engine.page_text(1)


@pytest.mark.parametrize("index", [-1, 2, True, 1.5])
def test_page_index_errors_are_explicit(index):
    with Pypdfium2Engine(make_pdf(["Only page"])) as engine:
        with pytest.raises(PdfPageIndexError):
            engine.page_text(index)


def test_bad_or_empty_pdf_raises_open_error():
    with pytest.raises(PdfOpenError):
        Pypdfium2Engine(b"")
    with pytest.raises(PdfOpenError):
        Pypdfium2Engine(b"not a PDF document")


def test_document_size_page_count_and_page_text_limits():
    pdf = make_pdf(["One", "Two"])
    with pytest.raises(PdfLimitError, match="bytes"):
        Pypdfium2Engine(pdf, max_pdf_bytes=len(pdf) - 1)
    with pytest.raises(PdfLimitError, match="páginas"):
        Pypdfium2Engine(pdf, max_pages=1)
    with Pypdfium2Engine(pdf, max_page_chars=2) as engine:
        with pytest.raises(PdfLimitError, match="caracteres"):
            engine.page_text(0)


def test_context_manager_closes_document_idempotently():
    engine = Pypdfium2Engine(make_pdf(["Resource cleanup"]))
    with engine as opened:
        assert opened.page_count == 1
    assert engine.closed
    engine.close()
    with pytest.raises(PdfClosedError):
        _ = engine.page_count
    with pytest.raises(PdfClosedError):
        engine.page_text(0)


@pytest.mark.parametrize("limit", [0, -1])
def test_limits_must_be_positive(limit):
    with pytest.raises(ValueError):
        Pypdfium2Engine(make_pdf(["Page"]), max_pages=limit)
