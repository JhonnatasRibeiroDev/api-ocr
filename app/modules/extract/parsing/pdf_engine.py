"""Minimal, resource-safe PDF text interface backed by pypdfium2.

Page indexes are zero based. This first implementation extracts each page's
plain text; it does not preserve layout, coordinates, or reading order.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

import pypdfium2 as pdfium

DEFAULT_MAX_PDF_BYTES = 50 * 1024 * 1024
DEFAULT_MAX_PAGES = 2_000
DEFAULT_MAX_PAGE_CHARS = 2_000_000


class PdfEngineError(RuntimeError):
    """Base class for expected PDF engine failures."""


class PdfOpenError(PdfEngineError):
    """The bytes could not be opened as a PDF document."""


class PdfPageError(PdfEngineError):
    """A page could not be read or its text could not be extracted."""


class PdfPageIndexError(PdfEngineError, IndexError):
    """The requested zero-based page index does not exist."""


class PdfLimitError(PdfEngineError):
    """A configured document or page limit was exceeded."""


class PdfClosedError(PdfEngineError):
    """An operation was attempted after the engine was closed."""


@runtime_checkable
class PdfEngine(Protocol):
    """Common contract for page-count and per-page text engines."""

    @property
    def page_count(self) -> int:
        """Return the number of pages in the opened document."""

    def page_text(self, page_index: int) -> str:
        """Return plain text for a zero-based page index."""

    def close(self) -> None:
        """Release native document resources; safe to call more than once."""

    def __enter__(self) -> PdfEngine: ...

    def __exit__(self, *_: object) -> None: ...


class Pypdfium2Engine:
    """Extract page count and plain text from PDF bytes using PDFium.

    The input is copied to immutable bytes only after its size is checked.
    Documents above ``max_pages`` are rejected at open time, and a page whose
    text layer exceeds ``max_page_chars`` is rejected before materializing the
    extracted string.
    """

    def __init__(
        self,
        pdf_bytes: bytes | bytearray | memoryview,
        *,
        max_pdf_bytes: int = DEFAULT_MAX_PDF_BYTES,
        max_pages: int = DEFAULT_MAX_PAGES,
        max_page_chars: int = DEFAULT_MAX_PAGE_CHARS,
    ) -> None:
        for name, limit in (
            ("max_pdf_bytes", max_pdf_bytes),
            ("max_pages", max_pages),
            ("max_page_chars", max_page_chars),
        ):
            if limit < 1:
                raise ValueError(f"{name} deve ser positivo")

        byte_length = pdf_bytes.nbytes if isinstance(pdf_bytes, memoryview) else len(pdf_bytes)
        if byte_length == 0:
            raise PdfOpenError("O PDF está vazio")
        if byte_length > max_pdf_bytes:
            raise PdfLimitError(f"PDF excede o limite de {max_pdf_bytes} bytes")

        self._data = bytes(pdf_bytes)
        self._max_page_chars = max_page_chars
        self._document = None
        self._page_count = 0
        try:
            self._document = pdfium.PdfDocument(self._data)
            self._page_count = len(self._document)
        except Exception as exc:
            self.close()
            raise PdfOpenError("Não foi possível abrir ou inspecionar o PDF") from exc

        if self._page_count > max_pages:
            self.close()
            raise PdfLimitError(f"PDF excede o limite de {max_pages} páginas")

    @property
    def page_count(self) -> int:
        self._ensure_open()
        return self._page_count

    @property
    def closed(self) -> bool:
        return self._document is None

    def page_text(self, page_index: int) -> str:
        self._ensure_open()
        assert self._document is not None
        if isinstance(page_index, bool) or not isinstance(page_index, int):
            raise PdfPageIndexError("page_index deve ser um inteiro zero based")
        if not 0 <= page_index < self._page_count:
            raise PdfPageIndexError(
                f"Índice de página {page_index} fora do intervalo [0, {self._page_count})"
            )

        page = None
        text_page = None
        try:
            page = self._document[page_index]
            text_page = page.get_textpage()
            char_count = text_page.count_chars()
            if char_count > self._max_page_chars:
                raise PdfLimitError(
                    f"Texto da página {page_index} excede o limite de "
                    f"{self._max_page_chars} caracteres"
                )
            return text_page.get_text_range()
        except PdfLimitError:
            raise
        except Exception as exc:
            raise PdfPageError(f"Falha ao extrair texto da página {page_index}") from exc
        finally:
            try:
                if text_page is not None:
                    text_page.close()
            finally:
                if page is not None:
                    page.close()

    def close(self) -> None:
        """Release the PDFium document once; repeated calls are harmless."""
        document, self._document = self._document, None
        if document is not None:
            document.close()

    def __enter__(self) -> Pypdfium2Engine:
        self._ensure_open()
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _ensure_open(self) -> None:
        if self._document is None:
            raise PdfClosedError("PdfEngine está fechado")
