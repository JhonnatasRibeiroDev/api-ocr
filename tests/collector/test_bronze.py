from __future__ import annotations

import hashlib
import re
import struct
import threading
import zlib
from pathlib import Path

import pytest

from app.modules.collector.bronze import (
    BlobIntegrityError,
    LocalBlobStore,
    PdfValidationError,
    UnsafeStoragePath,
    validate_pdf,
)


def _make_pdf(page_count: int = 1, *, encrypted: bool = False) -> bytes:
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids ["
        + b" ".join(f"{i} 0 R".encode() for i in range(3, 3 + page_count))
        + f"] /Count {page_count} >>".encode(),
    ]
    for _ in range(page_count):
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>")

    chunks = [b"%PDF-1.4\n"]
    offsets = [0]
    for obj_id, body in enumerate(objects, start=1):
        offsets.append(sum(map(len, chunks)))
        chunks.append(f"{obj_id} 0 obj\n".encode() + body + b"\nendobj\n")
    xref_offset = sum(map(len, chunks))
    chunks.append(f"xref\n0 {len(offsets)}\n".encode())
    chunks.append(b"0000000000 65535 f \n")
    chunks.extend(f"{offset:010d} 00000 n \n".encode() for offset in offsets[1:])
    encrypt = b" /Encrypt 4 0 R" if encrypted else b""
    chunks.append(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R".encode() + encrypt + b" >>\n")
    chunks.append(f"startxref\n{xref_offset}\n%%EOF\n".encode())
    return b"".join(chunks)


def _make_xref_stream_pdf() -> bytes:
    chunks = [b"%PDF-1.5\n"]
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>",
    ]
    offsets = [0]
    for object_id, body in enumerate(objects, start=1):
        offsets.append(sum(map(len, chunks)))
        chunks.append(f"{object_id} 0 obj\n".encode() + body + b"\nendobj\n")

    xref_offset = sum(map(len, chunks))
    offsets.append(xref_offset)
    entries = [struct.pack(">BIH", 0, 0, 65535)]
    entries.extend(struct.pack(">BIH", 1, offset, 0) for offset in offsets[1:])
    compressed = zlib.compress(b"".join(entries))
    chunks.append(
        f"4 0 obj\n<< /Type /XRef /Size 5 /Root 1 0 R /W [1 4 2] "
        f"/Filter /FlateDecode /Length {len(compressed)} >>\nstream\n".encode()
    )
    chunks.append(compressed + b"\nendstream\nendobj\n")
    chunks.append(f"startxref\n{xref_offset}\n%%EOF\n".encode())
    return b"".join(chunks)


def _make_incremental_pdf() -> bytes:
    original = _make_pdf()
    previous_xref = int(re.findall(rb"startxref\s+(\d+)", original)[-1])
    updated_pages_offset = len(original)
    updated_pages = b"2 0 obj\n<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>\nendobj\n"
    new_page_offset = updated_pages_offset + len(updated_pages)
    new_page = b"4 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>\nendobj\n"
    xref_offset = len(original) + len(updated_pages) + len(new_page)
    xref = (
        b"xref\n2 1\n"
        + f"{updated_pages_offset:010d} 00000 n \n".encode()
        + b"4 1\n"
        + f"{new_page_offset:010d} 00000 n \n".encode()
        + f"trailer\n<< /Size 5 /Root 1 0 R /Prev {previous_xref} >>\n".encode()
        + f"startxref\n{xref_offset}\n%%EOF\n".encode()
    )
    return original + updated_pages + new_page + xref


def test_validate_pdf_reports_digest_size_and_pages() -> None:
    data = _make_pdf(2)

    metadata = validate_pdf(data, content_type="application/octet-stream")

    assert metadata.sha256 == hashlib.sha256(data).hexdigest()
    assert metadata.size_bytes == len(data)
    assert metadata.page_count == 2
    assert metadata.mime_type == "application/pdf"


@pytest.mark.parametrize(
    ("data", "expected_pages"),
    [(_make_xref_stream_pdf(), 1), (_make_incremental_pdf(), 2)],
)
def test_validate_pdf_accepts_xref_streams_and_incremental_revisions(
    data: bytes, expected_pages: int
) -> None:
    metadata = validate_pdf(data)

    assert metadata.page_count == expected_pages


def test_validate_real_gazette_pdf_when_available() -> None:
    real_pdf = Path(__file__).resolve().parents[2].parent / "pdf-diario-oficial.pdf"
    if not real_pdf.exists():
        pytest.skip("real gazette PDF is not available in this checkout")

    metadata = validate_pdf(real_pdf.read_bytes())

    assert metadata.page_count == 11
    assert metadata.sha256 == "e64c49bd6e19240735b5ea4567839d1dd236574f8831d277dcdcdb210a61a5e8"


@pytest.mark.parametrize(
    ("data", "options", "message"),
    [
        ("<html>Dados inválidos</html>".encode(), {}, "header"),
        (_make_pdf()[:-12], {}, "EOF"),
        (_make_pdf() + b"extra", {}, "after PDF EOF"),
        (_make_pdf().replace(b"startxref\n", b"startxref\n999999\n"), {}, "startxref"),
        (_make_pdf(encrypted=True), {}, "encrypted"),
        (_make_pdf(2), {"max_pages": 1}, "page limit"),
        (_make_pdf(), {"max_bytes": 20}, "byte limit"),
    ],
)
def test_validate_pdf_rejects_invalid_or_limited_input(
    data: bytes, options: dict[str, int], message: str
) -> None:
    with pytest.raises(PdfValidationError, match=message):
        validate_pdf(data, **options)


def test_validate_pdf_rejects_html_mime_even_with_pdf_like_body() -> None:
    with pytest.raises(PdfValidationError, match="HTML response"):
        validate_pdf(_make_pdf(), content_type="text/html; charset=utf-8")


def test_validate_pdf_rejects_bad_xref_target() -> None:
    data = _make_pdf(2)
    malformed_xref = re.sub(rb"startxref\s+\d+", b"startxref\n8", data)

    with pytest.raises(PdfValidationError, match="startxref"):
        validate_pdf(malformed_xref)


def test_store_is_content_addressed_idempotent_and_readable(tmp_path: Path) -> None:
    content = _make_pdf(3)
    store = LocalBlobStore(tmp_path)

    first = store.put_if_absent(content, year=2026, issue_key="edicao=229-2026-12-02")
    second = store.put_if_absent(content, year=2026, issue_key="edicao=229-2026-12-02")

    assert first == second
    assert first.sha256 == hashlib.sha256(content).hexdigest()
    assert first.page_count == 3
    assert first.storage_uri == f"bronze/alepi/2026/edicao=229-2026-12-02/{first.sha256}.pdf"
    assert store.exists(first.sha256, year=2026, issue_key="edicao=229-2026-12-02")
    assert store.get(first.sha256, year=2026, issue_key="edicao=229-2026-12-02") == content
    assert store.metadata(first.sha256, year=2026, issue_key="edicao=229-2026-12-02") == first
    assert list((tmp_path / "alepi/2026/edicao=229-2026-12-02").glob("*.pdf")) == [
        tmp_path / "alepi/2026/edicao=229-2026-12-02" / f"{first.sha256}.pdf"
    ]


def test_store_rejects_invalid_pdf_without_writing_anything(tmp_path: Path) -> None:
    store = LocalBlobStore(tmp_path)

    with pytest.raises(PdfValidationError):
        store.put_if_absent(b"%PDF-1.4\nnot actually a pdf", year=2026, issue_key="issue-1")

    assert not list(tmp_path.rglob("*.pdf"))


@pytest.mark.parametrize(
    ("year", "issue_key"),
    [
        (2026, "../escape"),
        (2026, ".."),
        (2026, "issue/../../escape"),
        (2026, "issue\\escape"),
        (99, "issue-1"),
    ],
)
def test_store_rejects_unsafe_keys(tmp_path: Path, year: int, issue_key: str) -> None:
    store = LocalBlobStore(tmp_path)

    with pytest.raises(UnsafeStoragePath):
        store.put_if_absent(_make_pdf(), year=year, issue_key=issue_key)


def test_store_refuses_symlink_in_storage_path(tmp_path: Path) -> None:
    store = LocalBlobStore(tmp_path)
    outside = tmp_path.parent / f"{tmp_path.name}-outside"
    outside.mkdir()
    (tmp_path / "alepi").symlink_to(outside, target_is_directory=True)

    with pytest.raises(OSError):
        store.put_if_absent(_make_pdf(), year=2026, issue_key="issue-1")

    assert not list(outside.rglob("*.pdf"))


def test_existing_blob_is_verified_and_never_overwritten(tmp_path: Path) -> None:
    store = LocalBlobStore(tmp_path)
    metadata = store.put_if_absent(_make_pdf(), year=2026, issue_key="issue-1")
    blob_path = tmp_path / "alepi/2026/issue-1" / f"{metadata.sha256}.pdf"
    blob_path.write_bytes(_make_pdf(2))

    with pytest.raises(BlobIntegrityError):
        store.put_if_absent(_make_pdf(), year=2026, issue_key="issue-1")


def test_concurrent_puts_publish_one_complete_blob(tmp_path: Path) -> None:
    store = LocalBlobStore(tmp_path)
    content = _make_pdf(5)
    results = []
    failures = []

    def put() -> None:
        try:
            results.append(store.put_if_absent(content, year=2026, issue_key="issue-1"))
        except Exception as exc:  # captured so the main test thread can assert cleanly
            failures.append(exc)

    threads = [threading.Thread(target=put) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert not failures
    assert len(results) == 8
    assert len({result.sha256 for result in results}) == 1
    assert store.get(results[0].sha256, year=2026, issue_key="issue-1") == content


def test_admin_delete_requires_audit_context(tmp_path: Path) -> None:
    store = LocalBlobStore(tmp_path)
    metadata = store.put_if_absent(_make_pdf(), year=2026, issue_key="issue-1")

    with pytest.raises(ValueError, match="actor and reason"):
        store.delete(metadata.sha256, year=2026, issue_key="issue-1", actor="", reason="cleanup")

    assert store.delete(
        metadata.sha256,
        year=2026,
        issue_key="issue-1",
        actor="operator",
        reason="retention request",
    )
    assert not store.exists(metadata.sha256, year=2026, issue_key="issue-1")
