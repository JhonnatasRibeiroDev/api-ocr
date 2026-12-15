from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from scripts.benchmark_pdf_engines import benchmark_snapshot, take_snapshot


def _metrics(chars: int) -> dict[str, Any]:
    return {
        "elapsed_ms": 1.0,
        "page_count": 1,
        "pages_with_text": 1,
        "characters_total": chars,
        "failed_pages": 0,
        "errors": [],
    }


def test_snapshot_is_sorted_and_freezes_file_bytes(tmp_path: Path) -> None:
    (tmp_path / "b.pdf").write_bytes(b"second")
    (tmp_path / "a.pdf").write_bytes(b"first")

    snapshot = take_snapshot(tmp_path)
    (tmp_path / "c.pdf").write_bytes(b"later")

    assert [item.relative_path for item in snapshot] == ["a.pdf", "b.pdf"]
    assert snapshot[0].content == b"first"
    assert len(snapshot[0].sha256) == 64


def test_snapshot_enforces_per_pdf_and_total_byte_caps(tmp_path: Path) -> None:
    (tmp_path / "too-large.pdf").write_bytes(b"large")
    limited = take_snapshot(tmp_path, max_pdf_bytes=4)
    assert limited[0].content is None
    assert limited[0].error_type == "PdfLimitError"

    with pytest.raises(ValueError, match="total-byte cap"):
        take_snapshot(tmp_path, max_pdf_bytes=10, max_total_bytes=4)


def test_report_contains_only_aggregate_counts_not_extracted_text(tmp_path: Path) -> None:
    (tmp_path / "sample.pdf").write_bytes(b"pdf bytes")
    snapshot = take_snapshot(tmp_path)
    result = benchmark_snapshot(
        snapshot,
        pdfium_extractor=lambda _content: _metrics(11),
        pdfplumber_extractor=lambda _content: _metrics(14),
    )

    serialized = json.dumps(result)
    assert result["totals"]["pypdfium2"]["characters_total"] == 11
    assert result["totals"]["pdfplumber_pdfminer"]["characters_total"] == 14
    assert '"text"' not in serialized
    assert "pdf bytes" not in serialized
