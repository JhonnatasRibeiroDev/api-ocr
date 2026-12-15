"""List taxonomy-aligned lexical indicators by page for the local G1 sample.

This is a screening aid, not a publication classifier. It emits only edition,
page numbers, marker IDs from docs/07, and existing PDF hashes; it never prints
text extracted from PDFs. It reads local files only and invokes pdftotext.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

MARKERS: dict[str, re.Pattern[str]] = {
    "contract_extract": re.compile(
        r"EXTRATO\s+(?:DE|DO)\s+CONTRATO|PUBLICA[ÇC][ÃA]O\s+DO\s+CONTRATO",
        re.IGNORECASE,
    ),
    "contract_amendment": re.compile(
        r"(?:TERMO\s+)?ADITIVO\s+(?:AO\s+)?CONTRATO|PUBLICA[ÇC][ÃA]O\s+DO\s+(?:TERMO\s+)?ADITIVO",
        re.IGNORECASE,
    ),
    "procurement_notice": re.compile(
        r"AVISO\s+DE\s+(?:LICITA[ÇC][ÃA]O|PREG[ÃA]O)|PREG[ÃA]O\s+ELETR[ÔO]NICO|"
        r"HOMOLOGA[ÇC][ÃA]O|ADJUDICA[ÇC][ÃA]O",
        re.IGNORECASE,
    ),
    "personnel_change": re.compile(
        r"ATOS\s+DA\s+MESA\s+DIRETORA|\bPORTARIAS?\b|NOMEA[ÇC][ÃA]O|"
        r"EXONERA[ÇC][ÃA]O|DESIGNA[ÇC][ÃA]O",
        re.IGNORECASE,
    ),
    "notice_rectification": re.compile(r"RETIFICA[ÇC][ÃA]O|\bERRATA\b", re.IGNORECASE),
}


def page_indicators(pdf_path: Path) -> dict[str, list[int]]:
    completed = subprocess.run(
        ["pdftotext", "-layout", str(pdf_path), "-"],
        check=True,
        capture_output=True,
        text=True,
    )
    pages = completed.stdout.split("\f")
    result: dict[str, list[int]] = {}
    for marker_id, pattern in MARKERS.items():
        matches = [number for number, text in enumerate(pages, start=1) if pattern.search(text)]
        if matches:
            result[marker_id] = matches
    return result


def analyze(manifest_path: Path, study_root: Path) -> list[dict[str, object]]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    results = []
    for item in manifest["items"]:
        analysis = item.get("analysis", {})
        if analysis.get("status") != "analyzed":
            continue
        relative_pdf = Path(item["pdf_path"])
        pdf_path = (study_root / relative_pdf).resolve()
        if not pdf_path.is_relative_to(study_root.resolve()):
            raise ValueError(f"Caminho fora do diretório de estudo: {relative_pdf}")
        if not pdf_path.is_file():
            raise FileNotFoundError(pdf_path)
        results.append(
            {
                "issue_id": item["issue_id"],
                "pdf_path": relative_pdf.as_posix(),
                "sha256": analysis["sha256"],
                "page_count": analysis["page_count"],
                "markers_by_page": page_indicators(pdf_path),
            }
        )
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--manifest", type=Path, default=Path("data/study-g1/study-analysis-manifest.json")
    )
    parser.add_argument("--study-root", type=Path, default=Path("data/study-g1"))
    args = parser.parse_args()
    try:
        result = analyze(args.manifest, args.study_root)
    except (OSError, ValueError, json.JSONDecodeError, subprocess.CalledProcessError) as exc:
        print(f"Falha na análise local: {type(exc).__name__}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
