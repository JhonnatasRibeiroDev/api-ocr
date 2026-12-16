"""Compare local pypdfium2 and pdfplumber extraction without storing PDF text.

The input file list and bytes are snapshotted once before either engine runs,
so files added or replaced during a benchmark do not change its input set.
Output includes counts, hashes, timings, and sanitized error types only.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import platform
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from time import perf_counter
from typing import Any, Callable

import pdfplumber

from app.modules.extract.parsing import PdfLimitError, Pypdfium2Engine

DEFAULT_MAX_PDF_BYTES = 50 * 1024 * 1024
DEFAULT_MAX_TOTAL_BYTES = 256 * 1024 * 1024
DEFAULT_MAX_FILES = 500
DEFAULT_MAX_PAGES = 2_000
DEFAULT_MAX_PAGE_CHARS = 2_000_000


@dataclass(frozen=True)
class PdfSnapshot:
    relative_path: str
    sha256: str
    size_bytes: int
    content: bytes | None
    error_type: str | None = None


def take_snapshot(
    root: Path,
    *,
    max_pdf_bytes: int = DEFAULT_MAX_PDF_BYTES,
    max_total_bytes: int = DEFAULT_MAX_TOTAL_BYTES,
    max_files: int = DEFAULT_MAX_FILES,
) -> list[PdfSnapshot]:
    """Read a sorted, bounded set of local PDF bytes exactly once."""
    root = root.resolve(strict=True)
    paths = sorted(path for path in root.rglob("*.pdf") if path.is_file())
    if len(paths) > max_files:
        raise ValueError(f"PDF count exceeds configured cap ({max_files})")

    snapshots: list[PdfSnapshot] = []
    total_bytes = 0
    for path in paths:
        resolved = path.resolve()
        if not resolved.is_relative_to(root):
            continue
        relative_path = resolved.relative_to(root).as_posix()
        try:
            content = resolved.read_bytes()
        except OSError as exc:
            snapshots.append(PdfSnapshot(relative_path, "", 0, None, type(exc).__name__))
            continue
        size_bytes = len(content)
        if size_bytes > max_pdf_bytes:
            snapshots.append(
                PdfSnapshot(
                    relative_path,
                    hashlib.sha256(content).hexdigest(),
                    size_bytes,
                    None,
                    "PdfLimitError",
                )
            )
            continue
        total_bytes += size_bytes
        if total_bytes > max_total_bytes:
            raise ValueError(f"Snapshot exceeds configured total-byte cap ({max_total_bytes})")
        snapshots.append(
            PdfSnapshot(
                relative_path,
                hashlib.sha256(content).hexdigest(),
                size_bytes,
                content,
            )
        )
    return snapshots


def _new_engine_result() -> dict[str, Any]:
    return {
        "elapsed_ms": 0.0,
        "page_count": None,
        "pages_with_text": 0,
        "characters_total": 0,
        "failed_pages": 0,
        "errors": [],
    }


def extract_pdfium(
    content: bytes,
    *,
    max_pages: int = DEFAULT_MAX_PAGES,
    max_page_chars: int = DEFAULT_MAX_PAGE_CHARS,
) -> dict[str, Any]:
    result = _new_engine_result()
    started = perf_counter()
    try:
        with Pypdfium2Engine(
            content,
            max_pdf_bytes=DEFAULT_MAX_PDF_BYTES,
            max_pages=max_pages,
            max_page_chars=max_page_chars,
        ) as engine:
            result["page_count"] = engine.page_count
            for page_index in range(engine.page_count):
                try:
                    text = engine.page_text(page_index)
                    result["characters_total"] += len(text)
                    result["pages_with_text"] += bool(text.strip())
                except Exception as exc:  # Per-page failures are recorded without exception text.
                    result["failed_pages"] += 1
                    result["errors"].append(
                        {"scope": "page", "page": page_index + 1, "error_type": type(exc).__name__}
                    )
    except Exception as exc:  # Document failures are recorded without exception text.
        result["errors"].append({"scope": "document", "error_type": type(exc).__name__})
    finally:
        result["elapsed_ms"] = round((perf_counter() - started) * 1000, 3)
    return result


def extract_pdfplumber(
    content: bytes,
    *,
    max_pages: int = DEFAULT_MAX_PAGES,
    max_page_chars: int = DEFAULT_MAX_PAGE_CHARS,
) -> dict[str, Any]:
    result = _new_engine_result()
    started = perf_counter()
    try:
        with pdfplumber.open(io.BytesIO(content)) as pdf:
            result["page_count"] = len(pdf.pages)
            if len(pdf.pages) > max_pages:
                raise PdfLimitError(f"PDF exceeds configured page cap ({max_pages})")
            for page_index, page in enumerate(pdf.pages):
                try:
                    text = page.extract_text() or ""
                    if len(text) > max_page_chars:
                        raise PdfLimitError("Page text exceeds configured character cap")
                    result["characters_total"] += len(text)
                    result["pages_with_text"] += bool(text.strip())
                except Exception as exc:  # Per-page failures are recorded without exception text.
                    result["failed_pages"] += 1
                    result["errors"].append(
                        {"scope": "page", "page": page_index + 1, "error_type": type(exc).__name__}
                    )
    except Exception as exc:  # Document failures are recorded without exception text.
        result["errors"].append({"scope": "document", "error_type": type(exc).__name__})
    finally:
        result["elapsed_ms"] = round((perf_counter() - started) * 1000, 3)
    return result


def benchmark_snapshot(
    snapshots: list[PdfSnapshot],
    *,
    pdfium_extractor: Callable[..., dict[str, Any]] = extract_pdfium,
    pdfplumber_extractor: Callable[..., dict[str, Any]] = extract_pdfplumber,
) -> dict[str, Any]:
    """Run both engines against the immutable bytes in a snapshot."""
    rows = []
    for snapshot in snapshots:
        row: dict[str, Any] = {
            "path": snapshot.relative_path,
            "sha256": snapshot.sha256,
            "size_bytes": snapshot.size_bytes,
            "engines": {},
        }
        for engine_name, extractor in (
            ("pypdfium2", pdfium_extractor),
            ("pdfplumber_pdfminer", pdfplumber_extractor),
        ):
            if snapshot.content is None:
                result = _new_engine_result()
                result["errors"] = [
                    {"scope": "snapshot", "error_type": snapshot.error_type or "SnapshotError"}
                ]
            else:
                result = extractor(snapshot.content)
            row["engines"][engine_name] = result
        rows.append(row)

    totals = {}
    for engine_name in ("pypdfium2", "pdfplumber_pdfminer"):
        engine_rows = [row["engines"][engine_name] for row in rows]
        totals[engine_name] = {
            "elapsed_ms_sum": round(sum(row["elapsed_ms"] for row in engine_rows), 3),
            "page_count_sum": sum(row["page_count"] or 0 for row in engine_rows),
            "pages_with_text": sum(row["pages_with_text"] for row in engine_rows),
            "characters_total": sum(row["characters_total"] for row in engine_rows),
            "failed_documents": sum(
                any(error["scope"] in {"document", "snapshot"} for error in row["errors"])
                for row in engine_rows
            ),
            "failed_pages": sum(row["failed_pages"] for row in engine_rows),
        }
    return {"pdf_count": len(rows), "totals": totals, "files": rows}


def build_report(root: Path, *, max_files: int = DEFAULT_MAX_FILES) -> dict[str, Any]:
    snapshots = take_snapshot(root, max_files=max_files)
    snapshot_digest = hashlib.sha256()
    for snapshot in snapshots:
        snapshot_digest.update(snapshot.relative_path.encode("utf-8"))
        snapshot_digest.update(b"\0")
        snapshot_digest.update(snapshot.sha256.encode("ascii"))
        snapshot_digest.update(b"\0")
        snapshot_digest.update(str(snapshot.size_bytes).encode("ascii"))
        snapshot_digest.update(b"\n")
    benchmark = benchmark_snapshot(snapshots)
    return {
        "schema_version": 1,
        "created_at_utc": datetime.now(UTC).isoformat(),
        "root": root.name,
        "python_version": platform.python_version(),
        "engine_versions": {
            "pypdfium2": version("pypdfium2"),
            "pdfplumber": version("pdfplumber"),
        },
        "limits": {
            "max_files": max_files,
            "max_pdf_bytes": DEFAULT_MAX_PDF_BYTES,
            "max_total_bytes": DEFAULT_MAX_TOTAL_BYTES,
            "max_pages_per_pdf": DEFAULT_MAX_PAGES,
            "max_page_chars": DEFAULT_MAX_PAGE_CHARS,
        },
        "snapshot": {
            "pdf_count": len(snapshots),
            "readable_count": sum(snapshot.content is not None for snapshot in snapshots),
            "failed_count": sum(snapshot.content is None for snapshot in snapshots),
            "size_bytes": sum(snapshot.size_bytes for snapshot in snapshots),
            "sha256": snapshot_digest.hexdigest(),
        },
        **benchmark,
        "text_policy": "No extracted text is stored or printed; only character/page counts and error types.",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root", type=Path, default=Path("data/study-g1/blobs"), help="Raiz local de PDFs"
    )
    parser.add_argument("--output", type=Path, help="Arquivo JSON de métricas (opcional)")
    parser.add_argument("--max-files", type=int, default=DEFAULT_MAX_FILES)
    args = parser.parse_args(argv)
    if args.max_files < 1:
        parser.error("--max-files deve ser positivo")
    try:
        report = build_report(args.root, max_files=args.max_files)
        serialized = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(serialized, encoding="utf-8")
        else:
            print(serialized, end="")
    except (OSError, ValueError) as exc:
        print(f"Benchmark local interrompido: {type(exc).__name__}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
