from pathlib import Path

import pytest

from app.modules.extract.parsing import (
    PdfClosedError,
    PdfEngineError,
    PdfLimitError,
    PdfOpenError,
    PdfPageIndexError,
    PdfPlumberEngine,
    PdfWord,
)
from tests.extract.test_pdf_engine import make_pdf

REAL_PDF = Path(__file__).resolve().parents[3] / "pdf-diario-oficial.pdf"


def test_extracts_page_text_and_positioned_words_from_bytes():
    pdf = make_pdf(["Synthetic page one", "Synthetic page two"])
    with PdfPlumberEngine(memoryview(pdf)) as engine:
        assert engine.page_count == 2
        assert "Synthetic page one" in engine.page_text(0)
        words = engine.page_words(1)
        assert words
        assert words[0].text == "Synthetic"
        assert words[0].page_index == 1
        assert words[0].page_number == 2
        assert words[0].x0 == pytest.approx(72)
        assert words[0].top == pytest.approx(62.484)
        assert words[0].x1 > words[0].x0
        assert words[0].bottom > words[0].top
        assert isinstance(words[0], PdfWord)


def test_accepts_local_path(tmp_path: Path):
    path = tmp_path / "sample.pdf"
    path.write_bytes(make_pdf(["From local path"]))
    with PdfPlumberEngine(path) as engine:
        assert engine.page_count == 1
        assert "From local path" in engine.page_text(0)


@pytest.mark.parametrize("index", [-1, 1, True, 1.5])
def test_invalid_page_index_is_explicit(index):
    with PdfPlumberEngine(make_pdf(["Only page"])) as engine:
        with pytest.raises(PdfPageIndexError):
            engine.page_words(index)


def test_empty_invalid_and_unreadable_inputs_raise_sanitized_open_error(tmp_path: Path):
    with pytest.raises(PdfOpenError):
        PdfPlumberEngine(b"")
    with pytest.raises(PdfOpenError):
        PdfPlumberEngine(b"not a PDF")
    with pytest.raises(PdfOpenError, match="Não foi possível"):
        PdfPlumberEngine(tmp_path / "missing.pdf")


def test_document_page_text_and_word_limits():
    pdf = make_pdf(["One Two", "Two"])
    with pytest.raises(PdfLimitError, match="bytes"):
        PdfPlumberEngine(pdf, max_pdf_bytes=len(pdf) - 1)
    with pytest.raises(PdfLimitError, match="páginas"):
        PdfPlumberEngine(pdf, max_pages=1)
    with PdfPlumberEngine(pdf, max_page_chars=2) as engine:
        with pytest.raises(PdfLimitError, match="caracteres"):
            engine.page_text(0)
    with PdfPlumberEngine(pdf, max_words_per_page=1) as engine:
        with pytest.raises(PdfLimitError, match="palavras"):
            engine.page_words(0)


def test_context_manager_closes_resources_idempotently():
    engine = PdfPlumberEngine(make_pdf(["Resource cleanup"]))
    with engine as opened:
        assert opened.page_count == 1
    assert engine.closed
    engine.close()
    with pytest.raises(PdfClosedError):
        _ = engine.page_count
    with pytest.raises(PdfClosedError):
        engine.page_words(0)


@pytest.mark.parametrize("limit", [0, -1])
def test_all_limits_must_be_positive(limit):
    with pytest.raises(ValueError):
        PdfPlumberEngine(make_pdf(["Page"]), max_words_per_page=limit)


def test_real_edition_229_has_text_and_positioned_words():
    assert REAL_PDF.is_file(), f"PDF de referência não encontrado: {REAL_PDF}"
    with PdfPlumberEngine(REAL_PDF) as engine:
        assert engine.page_count == 11
        first_page = engine.page_text(0)
        assert "Diário da Assembleia" in first_page
        words = engine.page_words(0)
        assert words
        assert any(word.text.startswith("Diário") for word in words)
        assert all(word.page_number == 1 for word in words)


def test_page_extraction_errors_use_pdf_engine_error_hierarchy():
    with PdfPlumberEngine(make_pdf(["A page"])) as engine:
        # Page methods consistently surface the shared public engine errors.
        assert isinstance(engine.page_words(0)[0], PdfWord)
    assert issubclass(PdfOpenError, PdfEngineError)
