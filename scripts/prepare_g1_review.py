"""Prepare a privacy-minimized, human-pending G1 edition review manifest.

The tool reads only local PDFs. Extracted text remains in memory for lexical
candidate discovery and is never written, logged, or returned in the manifest.
Every proposed type and field value stays pending human confirmation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.modules.extract.parsing import Pypdfium2Engine

DEFAULT_MAX_PDF_BYTES = 50 * 1024 * 1024
DEFAULT_MAX_TOTAL_BYTES = 256 * 1024 * 1024
DEFAULT_MAX_FILES = 500
DEFAULT_MAX_PAGES = 2_000
DEFAULT_MAX_PAGE_CHARS = 2_000_000
MINIMUM_REVIEW_EDITIONS = 30
G1_MINIMUM_LABELED_EDITIONS = 30

# Codes and vocabulary come from docs/07-extratores-e-taxonomia.md. These are
# broad lexical hints only; they do not assign publication or field labels.
TYPE_SIGNALS: dict[str, re.Pattern[str]] = {
    "board_composition": re.compile(r"COMPOSI[ÇC][ÃA]O\s+DA\s+MESA\s+DIRETORA", re.I),
    "contract_extract": re.compile(r"PUBLICA[ÇC][ÃA]O\s+DO\s+CONTRATO", re.I),
    "contract_amendment": re.compile(
        r"PUBLICA[ÇC][ÃA]O\s+DO\s+(?:TERMO\s+)?ADITIVO|TERMO\s+ADITIVO\s+AO\s+CONTRATO", re.I
    ),
    "contract_increase": re.compile(r"OBJETIVO\s*:\s*ACR[ÉE]SCIMO", re.I),
    "notice_rectification": re.compile(
        r"RETIFICA[ÇC][ÃA]O\s+DE\s+EDITAL|EDITAL.{0,80}RETIFICA[ÇC][ÃA]O|\bERRATA\b", re.I
    ),
    "contest_result_preliminary": re.compile(
        r"RESULTADO\s+PRELIMINAR|RELA[ÇC][ÃA]O\s+PRELIMINAR", re.I
    ),
    "appointment": re.compile(r"\bNOMEA[ÇC][ÃA]O\b|\bNOMEAR\b|\bNOMEIA\b", re.I),
    "dismissal": re.compile(r"\bEXONERA[ÇC][ÃA]O\b|\bEXONERAR\b|\bEXONERA\b", re.I),
    "personnel_change": re.compile(
        r"ALTERA[ÇC][ÃA]O\s+(?:DE\s+)?(?:CARGO|LOTA[ÇC][ÃA]O)|MUDAN[ÇC]A\s+DE\s+LOTA[ÇC][ÃA]O", re.I
    ),
    "legislative_decree": re.compile(r"(?m)^\s*DECRETO\s+LEGISLATIVO\b", re.I),
    "administrative_act": re.compile(
        r"(?m)^\s*(?:ATO\s+DA\s+MESA\b|PORTARIA\s+(?:N[º°]|N[.]?)|RESOLU[ÇC][ÃA]O\s+(?:N[º°]|N[.]?))",
        re.I,
    ),
    "procurement_notice": re.compile(
        r"AVISO\s+DE\s+(?:LICITA[ÇC][ÃA]O|PREG[ÃA]O)|PREG[ÃA]O\s+ELETR[ÔO]NICO|"
        r"HOMOLOGA[ÇC][ÃA]O|ADJUDICA[ÇC][ÃA]O",
        re.I,
    ),
    "law": re.compile(r"(?m)^\s*LEI\s+(?:ESTADUAL\s+)?N[º°]\s*\d", re.I),
}

PENDING_FIELDS = (
    "page_start",
    "page_end",
    "administrative_process",
    "contract_number",
    "company.cnpj",
    "amount",
    "amount_type",
    "publication_date",
    "legal_basis",
    "evidence.page",
)


@dataclass(frozen=True)
class PageCandidate:
    source: str
    edition_id: str
    year: int | None
    number: str | None
    publication_date: str | None
    pdf_sha256: str
    page_number: int
    type_suggestions: tuple[str, ...]


@dataclass(frozen=True)
class LocalPdfSnapshot:
    path: Path
    relative_path: str
    size_bytes: int
    sha256: str
    content: bytes | None


def extract_type_suggestions(text: str) -> tuple[str, ...]:
    """Return taxonomy codes matching text, without retaining the text."""
    return tuple(code for code, pattern in TYPE_SIGNALS.items() if pattern.search(text))


def _edition_metadata(relative_path: Path) -> tuple[str, str, int | None, str | None, str | None]:
    path_text = relative_path.as_posix()
    match = re.match(
        r"(?P<source>[^/]+)/(?P<year>\d{4})/n-(?P<number>\d+)-(?P<date>\d{8})-[^/]+/",
        path_text,
    )
    if match is None:
        path_digest = hashlib.sha256(path_text.encode("utf-8")).hexdigest()
        return "unknown", f"unknown:{path_digest}", None, None, None
    source = match.group("source")
    year = int(match.group("year"))
    number = match.group("number")
    raw_date = match.group("date")
    date_iso = f"{raw_date[:4]}-{raw_date[4:6]}-{raw_date[6:8]}"
    edition_id = f"{source}:{year}:{number}:{date_iso}:0"
    return source, edition_id, year, number, date_iso


def _scan_pdf(
    path: Path,
    root: Path,
    content: bytes,
    sha256: str,
    *,
    max_pages: int,
) -> list[PageCandidate]:
    relative_path = path.resolve().relative_to(root.resolve())
    source, edition_id, year, number, publication_date = _edition_metadata(relative_path)
    result = []
    with Pypdfium2Engine(
        content,
        max_pdf_bytes=DEFAULT_MAX_PDF_BYTES,
        max_pages=max_pages,
        max_page_chars=DEFAULT_MAX_PAGE_CHARS,
    ) as engine:
        for page_index in range(engine.page_count):
            text = engine.page_text(page_index)
            result.append(
                PageCandidate(
                    source=source,
                    edition_id=edition_id,
                    year=year,
                    number=number,
                    publication_date=publication_date,
                    pdf_sha256=sha256,
                    page_number=page_index + 1,
                    type_suggestions=extract_type_suggestions(text),
                )
            )
    return result


def scan_local_pdfs(
    root: Path,
    *,
    max_files: int = DEFAULT_MAX_FILES,
    max_pdf_bytes: int = DEFAULT_MAX_PDF_BYTES,
    max_total_bytes: int = DEFAULT_MAX_TOTAL_BYTES,
    max_pages: int = DEFAULT_MAX_PAGES,
) -> tuple[list[PageCandidate], dict[str, Any]]:
    """Capture a bounded input snapshot and scan pages without writing text."""
    root = root.resolve(strict=True)
    paths = sorted(path for path in root.rglob("*.pdf") if path.is_file())
    if len(paths) > max_files:
        raise ValueError(f"PDF count exceeds configured cap ({max_files})")

    page_candidates: list[PageCandidate] = []
    failures: list[dict[str, str]] = []
    local_snapshot: list[LocalPdfSnapshot] = []
    snapshot_hash = hashlib.sha256()
    total_bytes = 0
    readable_count = 0
    rejected_path_count = 0
    for path in paths:
        resolved = path.resolve()
        if not resolved.is_relative_to(root):
            rejected_path_count += 1
            relative_path = path.relative_to(root).as_posix()
            path_reference = hashlib.sha256(relative_path.encode("utf-8")).hexdigest()
            failures.append(
                {"file_reference_sha256": path_reference, "error_type": "PathOutsideRootError"}
            )
            continue
        relative_path = resolved.relative_to(root).as_posix()
        try:
            content = resolved.read_bytes()
        except OSError as exc:
            path_reference = hashlib.sha256(relative_path.encode("utf-8")).hexdigest()
            failures.append(
                {"file_reference_sha256": path_reference, "error_type": type(exc).__name__}
            )
            continue
        size_bytes = len(content)
        sha256 = hashlib.sha256(content).hexdigest()
        snapshot_hash.update(relative_path.encode("utf-8"))
        snapshot_hash.update(b"\0")
        snapshot_hash.update(sha256.encode("ascii"))
        snapshot_hash.update(b"\0")
        snapshot_hash.update(str(size_bytes).encode("ascii"))
        snapshot_hash.update(b"\n")
        total_bytes += size_bytes
        if total_bytes > max_total_bytes:
            raise ValueError(f"Snapshot exceeds configured total-byte cap ({max_total_bytes})")
        if size_bytes > max_pdf_bytes:
            path_reference = hashlib.sha256(relative_path.encode("utf-8")).hexdigest()
            failures.append(
                {"file_reference_sha256": path_reference, "error_type": "PdfLimitError"}
            )
            local_snapshot.append(
                LocalPdfSnapshot(resolved, relative_path, size_bytes, sha256, None)
            )
            continue
        local_snapshot.append(
            LocalPdfSnapshot(resolved, relative_path, size_bytes, sha256, content)
        )

    # All readable byte payloads are frozen before any PDF engine starts.
    for snapshot_entry in local_snapshot:
        if snapshot_entry.content is None:
            continue
        try:
            page_candidates.extend(
                _scan_pdf(
                    snapshot_entry.path,
                    root,
                    snapshot_entry.content,
                    snapshot_entry.sha256,
                    max_pages=max_pages,
                )
            )
            readable_count += 1
        except Exception as exc:
            path_reference = hashlib.sha256(
                snapshot_entry.relative_path.encode("utf-8")
            ).hexdigest()
            failures.append(
                {"file_reference_sha256": path_reference, "error_type": type(exc).__name__}
            )

    summary = {
        "pdf_count": len(paths),
        "verified_local_path_count": len(local_snapshot),
        "verified_sha256_count": len({entry.sha256 for entry in local_snapshot}),
        "rejected_path_count": rejected_path_count,
        "readable_pdf_count": readable_count,
        "failed_pdf_count": len(failures),
        "edition_count": len({candidate.edition_id for candidate in page_candidates}),
        "page_count": len(page_candidates),
        "size_bytes": total_bytes,
        "sha256": snapshot_hash.hexdigest(),
        "failures": failures,
    }
    return page_candidates, summary


def _edition_type_suggestions(pages: list[PageCandidate]) -> tuple[str, ...]:
    return tuple(sorted({code for page in pages for code in page.type_suggestions}))


def _group_pages_by_edition(pages: list[PageCandidate]) -> dict[str, list[PageCandidate]]:
    unique = {(p.edition_id, p.pdf_sha256, p.page_number): p for p in pages}
    grouped: dict[str, list[PageCandidate]] = {}
    for candidate in unique.values():
        grouped.setdefault(candidate.edition_id, []).append(candidate)
    return grouped


def _edition_size_buckets(
    grouped: dict[str, list[PageCandidate]],
) -> dict[str, str]:
    ordered = sorted(grouped.items(), key=lambda item: (len(item[1]), item[0]))
    count = len(ordered)
    return {
        edition_id: ("small", "medium", "large")[min(2, (rank * 3) // count)]
        for rank, (edition_id, _) in enumerate(ordered)
    }


def _tie_breaker(edition_id: str, pages: list[PageCandidate], seed: int) -> str:
    references = ",".join(sorted(f"{page.pdf_sha256}:{page.page_number}" for page in pages))
    token = f"{seed}|{edition_id}|{references}"
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def select_edition_groups(
    pages: list[PageCandidate],
    *,
    target: int = MINIMUM_REVIEW_EDITIONS,
    seed: int = 20261215,
) -> list[list[PageCandidate]]:
    """Select distinct editions, balancing available years and type suggestions."""
    if target < 1:
        raise ValueError("target must be positive")
    if seed < 0:
        raise ValueError("seed must be non-negative")
    grouped = _group_pages_by_edition(pages)
    size_bucket_by_edition = _edition_size_buckets(grouped)
    remaining = list(grouped.items())
    selected: list[list[PageCandidate]] = []
    year_counts: Counter[str] = Counter()
    month_counts: Counter[str] = Counter()
    size_counts: Counter[str] = Counter()
    type_counts: Counter[str] = Counter()

    while remaining and len(selected) < target:

        def score(item: tuple[str, list[PageCandidate]]) -> tuple[int, int, int, int, int, str]:
            edition_id, edition_pages = item
            years = {page.year for page in edition_pages if page.year is not None}
            year_key = str(min(years)) if years else "unknown"
            dates = {
                page.publication_date[:7]
                for page in edition_pages
                if page.publication_date is not None
            }
            month_key = min(dates) if dates else "unknown"
            types = _edition_type_suggestions(edition_pages)
            type_max = max((type_counts[item] for item in types), default=target + 1)
            type_sum = sum(type_counts[item] for item in types)
            return (
                year_counts[year_key],
                month_counts[month_key],
                size_counts[size_bucket_by_edition[edition_id]],
                type_max,
                type_sum,
                _tie_breaker(edition_id, edition_pages, seed),
            )

        chosen_id, chosen_pages = min(remaining, key=score)
        remaining.remove((chosen_id, chosen_pages))
        selected.append(sorted(chosen_pages, key=lambda page: (page.pdf_sha256, page.page_number)))
        years = {page.year for page in chosen_pages if page.year is not None}
        year_counts[str(min(years)) if years else "unknown"] += 1
        dates = {
            page.publication_date[:7] for page in chosen_pages if page.publication_date is not None
        }
        month_counts[min(dates) if dates else "unknown"] += 1
        size_counts[size_bucket_by_edition[chosen_id]] += 1
        type_counts.update(_edition_type_suggestions(chosen_pages))
    return selected


def select_page_references(
    edition_pages: list[PageCandidate], *, seed: int, max_references: int = 10
) -> list[PageCandidate]:
    """Choose page/PDF references for an edition without affecting edition count."""
    if max_references < 1:
        raise ValueError("max_references must be positive")
    unique = {(page.pdf_sha256, page.page_number): page for page in edition_pages}
    remaining = list(unique.values())
    selected: list[PageCandidate] = []
    covered_types: set[str] = set()
    while remaining and len(selected) < max_references:
        scored = [
            (
                len(set(page.type_suggestions) - covered_types),
                _tie_breaker(page.edition_id, [page], seed),
                page,
            )
            for page in remaining
        ]
        newly_covered, _, chosen = max(scored, key=lambda item: (item[0], item[1]))
        if selected and newly_covered == 0:
            break
        selected.append(chosen)
        remaining.remove(chosen)
        covered_types.update(chosen.type_suggestions)
    if not selected and edition_pages:
        selected.append(
            min(edition_pages, key=lambda page: _tie_breaker(page.edition_id, [page], seed))
        )
    return selected


def _pending_value() -> dict[str, Any]:
    return {"value": None, "status": "pending_human"}


def build_review_manifest(
    pages: list[PageCandidate],
    snapshot: dict[str, Any],
    *,
    target: int = MINIMUM_REVIEW_EDITIONS,
    seed: int = 20261215,
    previous_manifest: dict[str, Any] | None = None,
) -> dict[str, Any]:
    existing_candidates = (
        [] if previous_manifest is None else previous_manifest.get("candidates", [])
    )
    if not isinstance(existing_candidates, list):
        raise ValueError("Existing review manifest has invalid candidates")

    pages_by_reference = {(page.edition_id, page.pdf_sha256, page.page_number) for page in pages}
    existing_edition_ids: set[str] = set()
    existing_candidate_ids: set[str] = set()
    preserved_candidates: list[dict[str, Any]] = []
    for candidate in existing_candidates:
        if not isinstance(candidate, dict):
            raise ValueError("Existing review manifest has invalid candidate")
        edition_id = candidate.get("edition_id")
        candidate_id = candidate.get("candidate_id")
        references = candidate.get("page_references")
        if not isinstance(edition_id, str) or not edition_id or not isinstance(candidate_id, str):
            raise ValueError("Existing review manifest has invalid candidate identity")
        if edition_id in existing_edition_ids or candidate_id in existing_candidate_ids:
            raise ValueError("Existing review manifest contains duplicate candidate identities")
        if not isinstance(references, list) or not references:
            raise ValueError("Existing review candidate has no page references")
        for reference in references:
            if not isinstance(reference, dict):
                raise ValueError("Existing review candidate has an invalid page reference")
            sha256 = reference.get("pdf_sha256")
            page_number = reference.get("page_reference")
            if (
                not isinstance(sha256, str)
                or not re.fullmatch(r"[0-9a-f]{64}", sha256)
                or not isinstance(page_number, int)
                or page_number < 1
                or (edition_id, sha256, page_number) not in pages_by_reference
            ):
                raise ValueError(
                    "Existing review reference does not resolve in current local snapshot"
                )
        existing_edition_ids.add(edition_id)
        existing_candidate_ids.add(candidate_id)
        # Round-trip through JSON ensures a detached copy and preserves every
        # existing structured label/review field exactly as stored.
        preserved_candidates.append(json.loads(json.dumps(candidate, ensure_ascii=False)))

    remaining_target = max(0, target - len(existing_edition_ids))
    pages_for_new_candidates = [
        page for page in pages if page.edition_id not in existing_edition_ids
    ]
    selected_editions = (
        select_edition_groups(pages_for_new_candidates, target=remaining_target, seed=seed)
        if remaining_target
        else []
    )
    size_buckets = _edition_size_buckets(_group_pages_by_edition(pages))
    candidate_rows = preserved_candidates
    next_candidate_number = 1
    for edition_pages in selected_editions:
        while f"g1-edition-{next_candidate_number:04d}" in existing_candidate_ids:
            next_candidate_number += 1
        candidate_id = f"g1-edition-{next_candidate_number:04d}"
        next_candidate_number += 1
        references = select_page_references(edition_pages, seed=seed)
        edition = edition_pages[0]
        edition_page_count = len({(page.pdf_sha256, page.page_number) for page in edition_pages})
        suggested_types = sorted({code for page in references for code in page.type_suggestions})
        candidate_rows.append(
            {
                "candidate_id": candidate_id,
                "source": edition.source,
                "edition_id": edition.edition_id,
                "year": edition.year,
                "issue_number": edition.number,
                "publication_date": edition.publication_date,
                "selection_strata": {
                    "year": edition.year if edition.year is not None else "unknown",
                    "month": edition.publication_date[:7]
                    if edition.publication_date is not None
                    else "unknown",
                    "edition_page_count": edition_page_count,
                    "size_tertile": size_buckets.get(edition.edition_id, "unknown"),
                },
                "candidate_type_suggestions": {
                    "status": "pending_human_confirmation",
                    "codes": suggested_types,
                },
                "page_references": [
                    {
                        "pdf_sha256": page.pdf_sha256,
                        "page_reference": page.page_number,
                        "reference_role": "entry_point" if page_index == 0 else "additional",
                        "candidate_type_suggestions": {
                            "status": "pending_human_confirmation",
                            "codes": list(page.type_suggestions),
                        },
                    }
                    for page_index, page in enumerate(references)
                ],
                "human_labels": {
                    "status": "pending_human",
                    "publication_type": _pending_value(),
                    "page_start": _pending_value(),
                    "page_end": _pending_value(),
                    "fields": {field: _pending_value() for field in PENDING_FIELDS[2:]},
                },
            }
        )

    page_reference_count = sum(
        len(candidate.get("page_references", [])) for candidate in candidate_rows
    )

    by_year = Counter(
        str(candidate.get("year")) if candidate.get("year") is not None else "unknown"
        for candidate in candidate_rows
    )
    by_month = Counter(
        candidate["publication_date"][:7]
        if candidate.get("publication_date") is not None
        else "unknown"
        for candidate in candidate_rows
    )
    by_size_tertile = Counter(
        candidate.get("selection_strata", {}).get("size_tertile", "unknown")
        for candidate in candidate_rows
    )
    by_suggested_type: Counter[str] = Counter()
    for candidate in candidate_rows:
        suggestions = candidate.get("candidate_type_suggestions", {})
        by_suggested_type.update(suggestions.get("codes", []))
    selected_edition_ids = {candidate["edition_id"] for candidate in candidate_rows}
    candidate_shortfall = max(0, target - len(selected_edition_ids))
    reviewed_count = sum(
        candidate.get("human_labels", {}).get("status") in {"human_labeled", "human_reviewed"}
        for candidate in candidate_rows
    )
    return {
        "schema_version": 1,
        "purpose": "G1 manual review candidate list; not an approved evaluation set",
        "seed": seed,
        "selection_unit": "distinct edition; page references are nested evidence and never count as editions",
        "target_distinct_editions": target,
        "candidate_count": len(candidate_rows),
        "candidate_shortfall_editions": candidate_shortfall,
        "unique_editions_in_candidates": len(selected_edition_ids),
        "candidate_page_reference_count": page_reference_count,
        "review_status": "pending_human",
        "reviewed_edition_count": reviewed_count,
        "g1_labeled_edition_target": G1_MINIMUM_LABELED_EDITIONS,
        "g1_labeled_edition_shortfall": max(0, G1_MINIMUM_LABELED_EDITIONS - reviewed_count),
        "snapshot": snapshot,
        "candidate_set_composition_not_frequency": {
            "by_year": dict(sorted(by_year.items())),
            "by_month": dict(sorted(by_month.items())),
            "by_size_tertile": dict(sorted(by_size_tertile.items())),
            "editions_by_candidate_type_suggestion": dict(sorted(by_suggested_type.items())),
        },
        "review_instructions": [
            "Abra localmente a edição identificada e confirme o SHA-256 antes de revisar.",
            "Cada item representa uma edição distinta; use as referências de página como pontos de entrada adicionais e confirme os limites das publicações, que podem ocupar várias páginas.",
            "Preencha publication_type, page_start/page_end e os campos aplicáveis somente após inspeção humana; registre NULL quando ausente e N/A quando não aplicável.",
            "Não copie CPF, nomes de pessoas privadas, listas de participantes nem trechos textuais para este manifesto; anote apenas rótulos e valores estruturados permitidos após revisão.",
            "Mantenha status pending_human até revisão concluída e faça segunda conferência em 10% dos rótulos, conforme docs/12 §13.1.",
        ],
        "candidates": candidate_rows,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("data/study-g1/blobs"))
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("docs/research/g1-candidatos-revisao.json"),
    )
    parser.add_argument(
        "--target",
        type=int,
        default=MINIMUM_REVIEW_EDITIONS,
        help="meta de edições distintas (referências de página não contam)",
    )
    parser.add_argument("--seed", type=int, default=20261215)
    args = parser.parse_args(argv)
    if args.target < 1:
        parser.error("--target deve ser positivo")
    try:
        pages, snapshot = scan_local_pdfs(args.root)
        previous_manifest = None
        if args.output.exists():
            previous_manifest = json.loads(args.output.read_text(encoding="utf-8"))
            if not isinstance(previous_manifest, dict):
                raise ValueError("Existing review manifest must be a JSON object")
        manifest = build_review_manifest(
            pages,
            snapshot,
            target=args.target,
            seed=args.seed,
            previous_manifest=previous_manifest,
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    except (OSError, ValueError) as exc:
        print(f"Preparação local interrompida: {type(exc).__name__}", file=sys.stderr)
        return 2
    print(
        f"Candidatos: {manifest['candidate_count']}; edições únicas: "
        f"{manifest['unique_editions_in_candidates']}; lacuna de edições candidatas: "
        f"{manifest['candidate_shortfall_editions']} edições."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
