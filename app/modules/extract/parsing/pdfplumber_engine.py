"""Layout-aware PDF text adapter backed by pdfplumber/pdfminer.

Indexes passed to this interface are zero based. Word coordinates are PDF
points from the page's top-left corner, matching pdfplumber's ``x0/top/x1/bottom``
fields; ``page_number`` is one based. This adapter only exposes extraction
primitives and does not perform OCR or apply document-specific rules.
"""

from __future__ import annotations

import io
import math
from dataclasses import dataclass
from pathlib import Path
from typing import TypeAlias, cast

import pdfplumber

from app.modules.extract.parsing.pdf_engine import (
    DEFAULT_MAX_PAGE_CHARS,
    DEFAULT_MAX_PAGES,
    DEFAULT_MAX_PDF_BYTES,
    PdfClosedError,
    PdfLimitError,
    PdfOpenError,
    PdfPageError,
    PdfPageIndexError,
)

PdfBytes: TypeAlias = bytes | bytearray | memoryview
PdfSource: TypeAlias = PdfBytes | str | Path
DEFAULT_MAX_WORDS_PER_PAGE = 200_000


@dataclass(frozen=True, slots=True)
class PdfWord:
    """A word and its page-relative bounding box in PDF points."""

    text: str
    x0: float
    top: float
    x1: float
    bottom: float
    page_index: int
    page_number: int


class PdfPlumberEngine:
    """Extract page text and positioned words from PDF bytes or a local path.

    Document size and page count are checked at open time. Text character and
    word-count caps are checked per page before returning extracted results.
    pdfminer must parse a page layout to expose its characters, so these output
    caps cannot prevent the parser's internal page-layout allocation.
    """

    def __init__(
        self,
        pdf_source: PdfSource,
        *,
        max_pdf_bytes: int = DEFAULT_MAX_PDF_BYTES,
        max_pages: int = DEFAULT_MAX_PAGES,
        max_page_chars: int = DEFAULT_MAX_PAGE_CHARS,
        max_words_per_page: int = DEFAULT_MAX_WORDS_PER_PAGE,
    ) -> None:
        for name, limit in (
            ("max_pdf_bytes", max_pdf_bytes),
            ("max_pages", max_pages),
            ("max_page_chars", max_page_chars),
            ("max_words_per_page", max_words_per_page),
        ):
            if limit < 1:
                raise ValueError(f"{name} deve ser positivo")

        self._max_page_chars = max_page_chars
        self._max_words_per_page = max_words_per_page
        self._pdf: pdfplumber.PDF | None = None

        try:
            if isinstance(pdf_source, (str, Path)):
                path = Path(pdf_source)
                size = path.stat().st_size
                if size == 0:
                    raise PdfOpenError("O PDF está vazio")
                self._check_size(size, max_pdf_bytes)
                self._pdf = pdfplumber.open(path)
            else:
                size = pdf_source.nbytes if isinstance(pdf_source, memoryview) else len(pdf_source)
                if size == 0:
                    raise PdfOpenError("O PDF está vazio")
                self._check_size(size, max_pdf_bytes)
                # Give pdfplumber an owned, immutable stream whose lifetime is
                # deterministically ended by PDF.close().
                self._pdf = pdfplumber.open(io.BytesIO(bytes(pdf_source)))
            self._page_count = len(self._pdf.pages)
        except (PdfLimitError, PdfOpenError):
            self.close()
            raise
        except Exception as exc:
            self.close()
            raise PdfOpenError("Não foi possível abrir ou inspecionar o PDF") from exc

        if self._page_count > max_pages:
            self.close()
            raise PdfLimitError(f"PDF excede o limite de {max_pages} páginas")

    @staticmethod
    def _check_size(size: int, max_pdf_bytes: int) -> None:
        if size > max_pdf_bytes:
            raise PdfLimitError(f"PDF excede o limite de {max_pdf_bytes} bytes")

    @property
    def page_count(self) -> int:
        self._ensure_open()
        return self._page_count

    @property
    def closed(self) -> bool:
        return self._pdf is None

    def page_text(self, page_index: int) -> str:
        page = self._get_page(page_index)
        try:
            if len(page.chars) > self._max_page_chars:
                raise PdfLimitError(
                    f"Texto da página {page_index} excede o limite de "
                    f"{self._max_page_chars} caracteres"
                )
            text = page.extract_text() or ""
            if len(text) > self._max_page_chars:
                raise PdfLimitError(
                    f"Texto da página {page_index} excede o limite de "
                    f"{self._max_page_chars} caracteres"
                )
            return text
        except PdfLimitError:
            raise
        except Exception as exc:
            raise PdfPageError(f"Falha ao extrair texto da página {page_index}") from exc

    def page_words(self, page_index: int) -> list[PdfWord]:
        """Return positioned words for a zero-based page index."""
        page = self._get_page(page_index)
        try:
            chars = page.chars
            if len(chars) > self._max_page_chars:
                raise PdfLimitError(
                    f"Texto da página {page_index} excede o limite de "
                    f"{self._max_page_chars} caracteres"
                )
            raw_words = page.extract_words()
            if len(raw_words) > self._max_words_per_page:
                raise PdfLimitError(
                    f"Palavras da página {page_index} excedem o limite de "
                    f"{self._max_words_per_page} palavras"
                )
            page_number = page.page_number
            words = []
            for raw in raw_words:
                text = raw.get("text")
                coords = (raw.get("x0"), raw.get("top"), raw.get("x1"), raw.get("bottom"))
                if not isinstance(text, str) or not all(
                    isinstance(value, (int, float))
                    and not isinstance(value, bool)
                    and math.isfinite(value)
                    for value in coords
                ):
                    raise ValueError("invalid word geometry")
                numeric_coords = cast(tuple[float, float, float, float], coords)
                x0, top, x1, bottom = (float(value) for value in numeric_coords)
                words.append(
                    PdfWord(
                        text=text,
                        x0=x0,
                        top=top,
                        x1=x1,
                        bottom=bottom,
                        page_index=page_index,
                        page_number=page_number,
                    )
                )
            return words
        except PdfLimitError:
            raise
        except Exception as exc:
            raise PdfPageError(f"Falha ao extrair palavras da página {page_index}") from exc

    def close(self) -> None:
        """Release parser and underlying stream resources; safe to repeat."""
        pdf, self._pdf = self._pdf, None
        if pdf is not None:
            pdf.close()

    def __enter__(self) -> PdfPlumberEngine:
        self._ensure_open()
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _get_page(self, page_index: int) -> pdfplumber.page.Page:
        self._ensure_open()
        if isinstance(page_index, bool) or not isinstance(page_index, int):
            raise PdfPageIndexError("page_index deve ser um inteiro zero based")
        if not 0 <= page_index < self._page_count:
            raise PdfPageIndexError(
                f"Índice de página {page_index} fora do intervalo [0, {self._page_count})"
            )
        assert self._pdf is not None
        try:
            return self._pdf.pages[page_index]
        except Exception as exc:
            raise PdfPageError(f"Falha ao acessar a página {page_index}") from exc

    def _ensure_open(self) -> None:
        if self._pdf is None:
            raise PdfClosedError("PdfPlumberEngine está fechado")
