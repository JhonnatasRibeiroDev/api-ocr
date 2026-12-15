"""Validated, content-addressed local storage for Bronze PDF documents."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import secrets
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Protocol

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_raw

logger = logging.getLogger(__name__)

DEFAULT_MAX_BYTES = 50 * 1024 * 1024
DEFAULT_MAX_PAGES = 2_000
_HASH_RE = re.compile(r"^[a-f0-9]{64}$")
_ISSUE_KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._=-]{0,127}$")
_HEADER_RE = re.compile(rb"%PDF-(?:1\.[0-7]|2\.0)")
_STARTXREF_RE = re.compile(rb"startxref\s+(\d+)\s*", re.DOTALL)


class PdfValidationError(ValueError):
    """Raised when bytes do not form an acceptable, structurally verifiable PDF."""


class UnsafeStoragePath(ValueError):
    """Raised when a storage key could escape or alias the Bronze root."""


class BlobIntegrityError(OSError):
    """Raised when an existing content-addressed object does not match its key."""


@dataclass(frozen=True, slots=True)
class PdfMetadata:
    sha256: str
    size_bytes: int
    page_count: int
    mime_type: str = "application/pdf"


@dataclass(frozen=True, slots=True)
class BlobMetadata(PdfMetadata):
    storage_uri: str = ""


class BlobStore(Protocol):
    """Storage contract for immutable validated PDF blobs."""

    def put_if_absent(
        self, content: bytes | BinaryIO, *, year: int, issue_key: str
    ) -> BlobMetadata:
        """Validate and atomically store a PDF, preserving existing content."""

    def get(self, sha256: str, *, year: int, issue_key: str) -> bytes:
        """Read a stored PDF after checking its content-addressed identity."""

    def exists(self, sha256: str, *, year: int, issue_key: str) -> bool:
        """Return whether the addressed blob exists as a regular file."""

    def metadata(self, sha256: str, *, year: int, issue_key: str) -> BlobMetadata | None:
        """Return verified PDF metadata, or None when the object is absent."""

    def delete(self, sha256: str, *, year: int, issue_key: str, actor: str, reason: str) -> bool:
        """Administratively delete a blob, recording who requested the deletion and why."""


def validate_pdf(
    content: bytes | bytearray | memoryview,
    *,
    content_type: str | None = None,
    max_bytes: int = DEFAULT_MAX_BYTES,
    max_pages: int = DEFAULT_MAX_PAGES,
) -> PdfMetadata:
    """Validate PDF framing and parse its cross-reference/page tree with PDFium."""
    if max_bytes <= 0 or max_pages <= 0:
        raise ValueError("max_bytes and max_pages must be positive")

    data = bytes(content)
    size = len(data)
    if size == 0:
        raise PdfValidationError("PDF is empty")
    if size > max_bytes:
        raise PdfValidationError(f"PDF exceeds the {max_bytes}-byte limit")
    if content_type:
        media_type = content_type.split(";", 1)[0].strip().lower()
        if media_type in {"text/html", "application/xhtml+xml"}:
            raise PdfValidationError("HTML response received instead of a PDF")
    if not _HEADER_RE.match(data[:16]):
        raise PdfValidationError("missing or unsupported PDF header")

    eof_matches = list(re.finditer(rb"%%EOF", data))
    if not eof_matches:
        raise PdfValidationError("missing PDF EOF marker")
    eof = eof_matches[-1]
    if data[eof.end() :].strip():
        raise PdfValidationError("unexpected data after PDF EOF marker")

    startxref_matches = list(_STARTXREF_RE.finditer(data[: eof.start()]))
    if not startxref_matches:
        raise PdfValidationError("missing PDF startxref")
    xref_offset = int(startxref_matches[-1].group(1))
    if xref_offset >= eof.start():
        raise PdfValidationError("startxref points outside the PDF body")
    _validate_xref_target(data, xref_offset, eof.start())
    xref_region = data[xref_offset : eof.start()]
    if re.search(rb"/Encrypt\b", xref_region):
        raise PdfValidationError("encrypted PDFs are not supported")

    try:
        document = pdfium.PdfDocument(data, password="")
    except (pdfium.PdfiumError, ValueError, OSError) as exc:
        raise PdfValidationError(
            "PDFium could not parse the PDF; the file may be truncated or corrupt"
        ) from exc

    try:
        if pdfium_raw.FPDF_GetSecurityHandlerRevision(document.raw) >= 0:
            raise PdfValidationError("encrypted PDFs are not supported")
        page_count = len(document)
        if page_count == 0:
            raise PdfValidationError("PDF contains no pages")
        if page_count > max_pages:
            raise PdfValidationError(f"PDF exceeds the {max_pages}-page limit")
        # Force PDFium to load every page so damaged page objects do not pass
        # merely because the document's page count was readable.
        for page_index in range(page_count):
            page = document.get_page(page_index)
            page.close()
    except PdfValidationError:
        raise
    except (pdfium.PdfiumError, ValueError, OSError) as exc:
        raise PdfValidationError(
            "PDFium could not load all pages; the PDF may be truncated or corrupt"
        ) from exc
    finally:
        document.close()

    if page_count == 0:
        raise PdfValidationError("PDF contains no verifiable page objects")
    if page_count > max_pages:
        raise PdfValidationError(f"PDF exceeds the {max_pages}-page limit")

    return PdfMetadata(
        sha256=hashlib.sha256(data).hexdigest(),
        size_bytes=size,
        page_count=page_count,
    )


class LocalBlobStore:
    """Filesystem BlobStore with no-follow directory access and atomic promotion."""

    def __init__(
        self,
        root: str | os.PathLike[str],
        *,
        max_bytes: int = DEFAULT_MAX_BYTES,
        max_pages: int = DEFAULT_MAX_PAGES,
    ) -> None:
        self.root = Path(root).expanduser().resolve()
        self.max_bytes = max_bytes
        self.max_pages = max_pages
        if max_bytes <= 0 or max_pages <= 0:
            raise ValueError("max_bytes and max_pages must be positive")
        self.root.mkdir(parents=True, exist_ok=True)

    def put_if_absent(
        self,
        content: bytes | BinaryIO,
        *,
        year: int,
        issue_key: str,
    ) -> BlobMetadata:
        data = _read_bounded(content, self.max_bytes)
        pdf = validate_pdf(data, max_bytes=self.max_bytes, max_pages=self.max_pages)
        directory_parts = _key_parts(year, issue_key)
        root_fd = self._open_root()
        try:
            directory_fd = _open_directory_chain(root_fd, directory_parts, create=True)
        finally:
            os.close(root_fd)

        filename = f"{pdf.sha256}.pdf"
        try:
            try:
                existing_fd = os.open(
                    filename,
                    os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC,
                    dir_fd=directory_fd,
                )
            except FileNotFoundError:
                existing_fd = None
            if existing_fd is not None:
                try:
                    existing_data = _read_fd_bounded(existing_fd, self.max_bytes)
                    _assert_blob(existing_data, pdf.sha256, pdf.size_bytes)
                    existing_pdf = validate_pdf(
                        existing_data, max_bytes=self.max_bytes, max_pages=self.max_pages
                    )
                    return _blob_metadata(existing_pdf, _storage_uri(directory_parts, filename))
                finally:
                    os.close(existing_fd)

            temp_name: str | None = None
            try:
                temp_name = f".bronze-{secrets.token_hex(16)}.tmp"
                fd = os.open(
                    temp_name,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                    0o640,
                    dir_fd=directory_fd,
                )
                try:
                    _write_all(fd, data)
                    os.fsync(fd)
                finally:
                    os.close(fd)
                try:
                    os.link(
                        temp_name,
                        filename,
                        src_dir_fd=directory_fd,
                        dst_dir_fd=directory_fd,
                        follow_symlinks=False,
                    )
                except FileExistsError:
                    final_fd = os.open(
                        filename,
                        os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC,
                        dir_fd=directory_fd,
                    )
                    try:
                        final_data = _read_fd_bounded(final_fd, self.max_bytes)
                        _assert_blob(final_data, pdf.sha256, pdf.size_bytes)
                    finally:
                        os.close(final_fd)
                os.fsync(directory_fd)
            finally:
                if temp_name is not None:
                    try:
                        os.unlink(temp_name, dir_fd=directory_fd)
                    except FileNotFoundError:
                        pass
            return _blob_metadata(pdf, _storage_uri(directory_parts, filename))
        finally:
            os.close(directory_fd)

    def get(self, sha256: str, *, year: int, issue_key: str) -> bytes:
        directory_fd, filename = self._open_blob(sha256, year, issue_key)
        try:
            fd = os.open(filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=directory_fd)
            try:
                data = _read_fd_bounded(fd, self.max_bytes)
            finally:
                os.close(fd)
        finally:
            os.close(directory_fd)
        _assert_blob(data, sha256)
        validate_pdf(data, max_bytes=self.max_bytes, max_pages=self.max_pages)
        return data

    def exists(self, sha256: str, *, year: int, issue_key: str) -> bool:
        try:
            directory_fd, filename = self._open_blob(sha256, year, issue_key)
        except FileNotFoundError:
            return False
        try:
            try:
                info = os.stat(filename, dir_fd=directory_fd, follow_symlinks=False)
            except FileNotFoundError:
                return False
            if not stat.S_ISREG(info.st_mode):
                raise BlobIntegrityError("blob path is not a regular file")
            return True
        finally:
            os.close(directory_fd)

    def metadata(self, sha256: str, *, year: int, issue_key: str) -> BlobMetadata | None:
        try:
            data = self.get(sha256, year=year, issue_key=issue_key)
        except FileNotFoundError:
            return None
        pdf = validate_pdf(data, max_bytes=self.max_bytes, max_pages=self.max_pages)
        return _blob_metadata(pdf, _storage_uri(_key_parts(year, issue_key), f"{sha256}.pdf"))

    def delete(
        self,
        sha256: str,
        *,
        year: int,
        issue_key: str,
        actor: str,
        reason: str,
    ) -> bool:
        if not actor.strip() or not reason.strip():
            raise ValueError("actor and reason are required for administrative deletion")
        directory_fd, filename = self._open_blob(sha256, year, issue_key)
        try:
            try:
                os.unlink(filename, dir_fd=directory_fd)
            except FileNotFoundError:
                return False
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
        logger.warning(
            "bronze_blob_deleted",
            extra={
                "sha256": sha256,
                "year": year,
                "issue_key": issue_key,
                "actor": actor,
                "reason": reason,
            },
        )
        return True

    def _open_root(self) -> int:
        return os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)

    def _open_blob(self, sha256: str, year: int, issue_key: str) -> tuple[int, str]:
        if not _HASH_RE.fullmatch(sha256):
            raise UnsafeStoragePath("sha256 must be 64 lowercase hexadecimal characters")
        root_fd = self._open_root()
        try:
            directory_fd = _open_directory_chain(root_fd, _key_parts(year, issue_key), create=False)
        finally:
            os.close(root_fd)
        return directory_fd, f"{sha256}.pdf"


def _read_bounded(content: bytes | BinaryIO, max_bytes: int) -> bytes:
    if isinstance(content, (bytes, bytearray, memoryview)):
        data = bytes(content)
        if len(data) > max_bytes:
            raise PdfValidationError(f"PDF exceeds the {max_bytes}-byte limit")
        return data
    if not hasattr(content, "read"):
        raise TypeError("content must be bytes or a binary file-like object")
    chunks: list[bytes] = []
    size = 0
    while True:
        chunk = content.read(min(1024 * 1024, max_bytes + 1 - size))
        if not chunk:
            break
        if not isinstance(chunk, bytes):
            raise TypeError("content stream must return bytes")
        size += len(chunk)
        if size > max_bytes:
            raise PdfValidationError(f"PDF exceeds the {max_bytes}-byte limit")
        chunks.append(chunk)
    return b"".join(chunks)


def _validate_xref_target(data: bytes, offset: int, eof_offset: int) -> None:
    target = data[offset:eof_offset]
    if re.match(rb"xref(?:\s|$)", target):
        if re.search(rb"\btrailer\s*<<", target) is None:
            raise PdfValidationError("cross-reference table has no trailer dictionary")
        return

    object_header = re.match(rb"\d+\s+\d+\s+obj\b", target)
    if object_header is None:
        raise PdfValidationError("startxref does not point to an xref table or stream")
    stream_start = re.search(rb"\bstream\s*\r?\n", target)
    if (
        re.search(rb"/Type\s*/XRef\b", target[: stream_start.start() if stream_start else 65536])
        is None
        or stream_start is None
        or re.search(rb"\bendstream\b", target[stream_start.end() :]) is None
    ):
        raise PdfValidationError("startxref does not point to a complete xref stream")


def _read_fd_bounded(fd: int, max_bytes: int) -> bytes:
    with os.fdopen(os.dup(fd), "rb") as stream:
        return _read_bounded(stream, max_bytes)


def _assert_blob(data: bytes, expected_hash: str, expected_size: int | None = None) -> None:
    actual_hash = hashlib.sha256(data).hexdigest()
    if actual_hash != expected_hash or (expected_size is not None and len(data) != expected_size):
        raise BlobIntegrityError(f"content-addressed blob mismatch for {expected_hash}")


def _key_parts(year: int, issue_key: str) -> tuple[str, str, str]:
    if isinstance(year, bool) or not isinstance(year, int) or not 1000 <= year <= 9999:
        raise UnsafeStoragePath("year must be a four-digit integer")
    if (
        not isinstance(issue_key, str)
        or not _ISSUE_KEY_RE.fullmatch(issue_key)
        or issue_key in {".", ".."}
        or ".." in issue_key
    ):
        raise UnsafeStoragePath("issue_key must be a safe single path segment")
    return "alepi", str(year), issue_key


def _open_directory_chain(root_fd: int, parts: tuple[str, ...], *, create: bool) -> int:
    current_fd = os.dup(root_fd)
    try:
        for part in parts:
            if create:
                try:
                    os.mkdir(part, mode=0o750, dir_fd=current_fd)
                except FileExistsError:
                    pass
            next_fd = os.open(
                part,
                os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC,
                dir_fd=current_fd,
            )
            os.close(current_fd)
            current_fd = next_fd
        return current_fd
    except Exception:
        os.close(current_fd)
        raise


def _storage_uri(parts: tuple[str, ...], filename: str) -> str:
    return "bronze/" + "/".join((*parts, filename))


def _blob_metadata(pdf: PdfMetadata, storage_uri: str) -> BlobMetadata:
    return BlobMetadata(
        sha256=pdf.sha256,
        size_bytes=pdf.size_bytes,
        page_count=pdf.page_count,
        mime_type=pdf.mime_type,
        storage_uri=storage_uri,
    )


def _write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        written = os.write(fd, view)
        view = view[written:]
