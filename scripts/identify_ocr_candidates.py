"""Offline triage of local G1 PDF pages that may need OCR.

Reads PDFs under a local blob root, never prints page text, and reports only counts,
edition folder names, SHA-256 prefixes and page numbers. A page is an OCR *candidate*
when its useful body text is small while images cover a large part of the page. A
candidate is not a confirmed scan and not a human review.

Read-only: no network, no writes outside the optional --json-out file.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import resource
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import pypdfium2 as pdfium

DEFAULT_ROOT = Path("data/study-g1/blobs")
IMAGE_OBJECT_TYPE = getattr(pdfium.raw, "FPDF_PAGEOBJ_IMAGE", 3)
GRID_SIZE = 40
IMAGE_COVERAGE_MIN = 0.40
# Lower bound for human review (never an automatic OCR decision): partial image cover.
PARTIAL_IMAGE_COVERAGE_MIN = 0.20
USEFUL_CHARS_MAX = 300

# Masthead text printed on every page of the Diário. It is not body text.
_MASTHEAD_RES = [
    re.compile(r"\d*\s*Diário da Assembleia\s*\d*"),
    re.compile(r"ESTADO DO PIAUÍ\s*PODER LEGISLATIVO"),
    re.compile(
        r"ANO\s+[IVXLCDM]+\s*-\s*N[°º]\s*\d+\s*-\s*Teresina\s*\(PI\),?\s*"
        r"\d{1,2}\s+de\s+\w+\s+de\s+\d{4}\.?"
    ),
]
_ALNUM_RE = re.compile(r"[^\W_]")


@dataclass(frozen=True)
class PageFeatures:
    page_number: int
    useful_chars: int
    image_coverage: float
    category: str


def strip_masthead(text: str) -> str:
    for pattern in _MASTHEAD_RES:
        text = pattern.sub(" ", text)
    return text


def useful_char_count(text: str) -> int:
    return len(_ALNUM_RE.findall(strip_masthead(text)))


REVIEW_CATEGORIES = ("partial_image_review", "mixed_image_text_review")


def classify(useful_chars: int, image_coverage: float) -> str:
    """Return one category. Only ocr_candidate asks for OCR; the review categories do not.

    - ocr_candidate: image cover >= 0.40 and useful text < 300 (unchanged rule).
    - partial_image_review: 0.20 <= image cover < 0.40 and useful text < 300. Sparse text
      with a partial image; may be a scanned body that is smaller than the page.
    - mixed_image_text_review: image cover >= 0.20 and useful text >= 300. Typed body
      with an image block (for example a scanned extract) that the text layer misses.
    - text_layer: image cover < 0.20 and useful text >= 300.
    - sparse_text: image cover < 0.20 and 0 < useful text < 300.
    - no_text: image cover < 0.20 and no useful text.
    """
    if image_coverage >= IMAGE_COVERAGE_MIN and useful_chars < USEFUL_CHARS_MAX:
        return "ocr_candidate"
    if image_coverage >= PARTIAL_IMAGE_COVERAGE_MIN:
        if useful_chars >= USEFUL_CHARS_MAX:
            return "mixed_image_text_review"
        return "partial_image_review"
    if useful_chars >= USEFUL_CHARS_MAX:
        return "text_layer"
    if useful_chars > 0:
        return "sparse_text"
    return "no_text"


def _covered_cells(bounds: tuple[float, float, float, float], width: float, height: float):
    left, bottom, right, top = bounds
    left, right = max(0.0, min(left, right)), min(width, max(left, right))
    bottom, top = max(0.0, min(bottom, top)), min(height, max(bottom, top))
    if right <= left or top <= bottom or width <= 0 or height <= 0:
        return
    x0 = int(left / width * GRID_SIZE)
    x1 = min(GRID_SIZE - 1, int(max(left, right - 1e-9) / width * GRID_SIZE))
    y0 = int(bottom / height * GRID_SIZE)
    y1 = min(GRID_SIZE - 1, int(max(bottom, top - 1e-9) / height * GRID_SIZE))
    for gy in range(y0, y1 + 1):
        for gx in range(x0, x1 + 1):
            yield gx, gy


def image_coverage(page: Any) -> float:
    """Fraction of the page grid touched by image objects (nested forms included)."""
    width, height = page.get_width(), page.get_height()
    covered: set[tuple[int, int]] = set()
    for obj in page.get_objects(filter=[IMAGE_OBJECT_TYPE], max_depth=15):
        covered.update(_covered_cells(obj.get_bounds(), width, height))
    return len(covered) / (GRID_SIZE * GRID_SIZE)


def analyze_pdf_bytes(data: bytes) -> list[PageFeatures]:
    """Per-page features for an in-memory PDF. Page text is never returned."""
    document = pdfium.PdfDocument(data, password="")
    try:
        results: list[PageFeatures] = []
        for index in range(len(document)):
            page = document[index]
            try:
                textpage = page.get_textpage()
                try:
                    chars = useful_char_count(textpage.get_text_range())
                finally:
                    textpage.close()
                coverage = image_coverage(page)
                results.append(
                    PageFeatures(
                        page_number=index + 1,
                        useful_chars=chars,
                        image_coverage=round(coverage, 4),
                        category=classify(chars, coverage),
                    )
                )
            finally:
                page.close()
        return results
    finally:
        document.close()


def analyze_pdf(path: Path) -> list[PageFeatures]:
    return analyze_pdf_bytes(path.read_bytes())


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def scan_root(root: Path) -> dict[str, Any]:
    """Analyze every PDF under root once per content hash; report duplicates by folder."""
    pdfs = sorted(root.glob("*/*/*/*.pdf"))
    files: list[dict[str, Any]] = []
    failures: list[dict[str, str]] = []
    for path in pdfs:
        expected = path.stem
        try:
            actual = sha256_of(path)
            if actual != expected:
                failures.append(
                    {
                        "edition_dir": path.parent.name,
                        "sha256_prefix": expected[:12],
                        "error": "sha256_mismatch",
                    }
                )
                continue
            pages = analyze_pdf(path)
        except Exception as exc:  # noqa: BLE001 - report only the exception class
            failures.append(
                {
                    "edition_dir": path.parent.name,
                    "sha256_prefix": expected[:12],
                    "error": type(exc).__name__,
                }
            )
            continue
        files.append(
            {
                "year": path.parent.parent.name,
                "edition_dir": path.parent.name,
                "sha256": expected,
                "page_count": len(pages),
                "pages": [asdict(page) for page in pages],
            }
        )
    return {"pdf_count": len(pdfs), "files": files, "failures": failures}


def summarize(scan: dict[str, Any]) -> dict[str, Any]:
    counts: dict[str, int] = {}
    candidates: list[dict[str, Any]] = []
    reviews: list[dict[str, Any]] = []
    pages_total = 0
    editions: set[str] = set()
    for item in scan["files"]:
        editions.add(item["edition_dir"])
        for page in item["pages"]:
            pages_total += 1
            counts[page["category"]] = counts.get(page["category"], 0) + 1
            if page["category"] == "ocr_candidate":
                candidates.append(
                    {
                        "year": item["year"],
                        "edition_dir": item["edition_dir"],
                        "sha256_prefix": item["sha256"][:12],
                        "page_number": page["page_number"],
                        "useful_chars": page["useful_chars"],
                        "image_coverage": page["image_coverage"],
                    }
                )
            if page["category"] in REVIEW_CATEGORIES:
                reviews.append(
                    {
                        "category": page["category"],
                        "year": item["year"],
                        "edition_dir": item["edition_dir"],
                        "sha256_prefix": item["sha256"][:12],
                        "page_number": page["page_number"],
                        "useful_chars": page["useful_chars"],
                        "image_coverage": page["image_coverage"],
                    }
                )
    candidate_editions = sorted({c["edition_dir"] for c in candidates})
    review_editions = sorted({r["edition_dir"] for r in reviews})
    return {
        "pdf_files_scanned": len(scan["files"]),
        "pdf_files_found": scan["pdf_count"],
        "failures": scan["failures"],
        "unique_editions_scanned": len(editions),
        "pages_total": pages_total,
        "category_counts": counts,
        "ocr_candidate_pages": len(candidates),
        "ocr_candidate_editions": len(candidate_editions),
        "ocr_candidates": candidates,
        "review_pages": len(reviews),
        "review_editions": len(review_editions),
        "review_list": reviews,
        "thresholds": {
            "image_coverage_min": IMAGE_COVERAGE_MIN,
            "partial_image_coverage_min": PARTIAL_IMAGE_COVERAGE_MIN,
            "useful_chars_max": USEFUL_CHARS_MAX,
            "grid_size": GRID_SIZE,
        },
    }


def _limit_memory(megabytes: int) -> None:
    limit = megabytes * 1024 * 1024
    _soft, hard = resource.getrlimit(resource.RLIMIT_AS)
    resource.setrlimit(resource.RLIMIT_AS, (limit, hard))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="Diretório de blobs local")
    parser.add_argument(
        "--json-out", type=Path, default=None, help="Arquivo JSON com contagens e candidatos"
    )
    parser.add_argument("--max-memory-mb", type=int, default=1536, help="Limite de memória virtual")
    args = parser.parse_args(argv)
    if args.max_memory_mb > 0:
        _limit_memory(args.max_memory_mb)
    scan = scan_root(args.root)
    summary = summarize(scan)
    if args.json_out:
        # Per-page features only: counts, page numbers and hash prefixes. No page text.
        detail = {"summary": summary, "files": scan["files"]}
        args.json_out.write_text(
            json.dumps(detail, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    compact = {k: v for k, v in summary.items() if k not in ("ocr_candidates", "review_list")}
    sys.stdout.write(json.dumps(compact, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
