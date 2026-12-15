"""Propose G1 editions from a saved historical ALEPI census; never access the network."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import tempfile
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Any

PORTAL_HASH_RE = re.compile(r"^[0-9a-fA-F]{32}$")


def _load_editions(path: Path) -> tuple[list[dict[str, Any]], str]:
    raw_bytes = path.read_bytes()
    payload = json.loads(raw_bytes)
    editions = payload.get("editions") if isinstance(payload, dict) else payload
    if not isinstance(editions, list):
        raise ValueError("Censo precisa ser uma lista ou um objeto com 'editions' como lista")
    if not all(isinstance(item, dict) for item in editions):
        raise ValueError("Cada edição do censo precisa ser um objeto")
    return editions, hashlib.sha256(raw_bytes).hexdigest()


def _edition_fields(row: dict[str, Any], source_index: int) -> dict[str, Any]:
    number = row.get("numero")
    raw_date = row.get("data")
    if not isinstance(number, (str, int)) or not re.fullmatch(r"\d+", str(number).strip()):
        raise ValueError(f"Edição na posição {source_index} tem número inválido")
    if not isinstance(raw_date, str):
        raise ValueError(f"Edição na posição {source_index} não tem data textual")
    try:
        publication_date = datetime.strptime(raw_date, "%d/%m/%Y").date()
    except ValueError as exc:
        raise ValueError(f"Edição na posição {source_index} tem data inválida") from exc
    files = row.get("arquivos", [])
    if not isinstance(files, list) or not all(isinstance(file, dict) for file in files):
        raise ValueError(f"Edição na posição {source_index} tem 'arquivos' inválido")
    portal_hashes: list[str] = []
    for file in files:
        value = file.get("hash")
        if value is None:
            continue
        if not isinstance(value, str) or not PORTAL_HASH_RE.fullmatch(value):
            raise ValueError(f"Edição na posição {source_index} tem hash de portal inválido")
        portal_hashes.append(value.lower())
    normalized_number = str(int(str(number).strip()))
    return {
        "source_index": source_index,
        "number": str(number).strip(),
        "publication_date": publication_date.isoformat(),
        "year": publication_date.year,
        "base_identity": (normalized_number, publication_date),
        "portal_hashes": sorted(set(portal_hashes)),
    }


def _selected_base(issue_id: str) -> tuple[str, date] | None:
    parts = issue_id.split(":")
    if len(parts) != 5 or parts[0] != "alepi":
        return None
    try:
        return str(int(parts[2])), date.fromisoformat(parts[3])
    except ValueError:
        return None


def _balanced_order(rows: list[dict[str, Any]], seed: int, limit: int) -> list[dict[str, Any]]:
    by_year: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        token = f"{seed}|{row['issue_id']}|{'|'.join(row['portal_hashes'])}"
        row["_order_key"] = hashlib.sha256(token.encode("utf-8")).hexdigest()
        by_year[row["year"]].append(row)
    for year_rows in by_year.values():
        year_rows.sort(key=lambda row: (row["_order_key"], row["issue_id"]))
    ordered: list[dict[str, Any]] = []
    years = sorted(by_year)
    while len(ordered) < limit:
        advanced = False
        for year in years:
            if by_year[year]:
                ordered.append(by_year[year].pop(0))
                advanced = True
                if len(ordered) == limit:
                    break
        if not advanced:
            break
    for row in ordered:
        row.pop("_order_key", None)
    return ordered


def build_proposal(
    editions: list[dict[str, Any]],
    selected_issue_ids: list[str],
    *,
    census_sha256: str,
    historical_snapshot_date: str,
    seed: int = 20261215,
    limit: int = 30,
) -> dict[str, Any]:
    """Build candidates from census metadata while withholding ambiguous identities."""
    if limit < 0:
        raise ValueError("limit precisa ser >= 0")
    try:
        snapshot_date = date.fromisoformat(historical_snapshot_date)
    except ValueError as exc:
        raise ValueError("historical_snapshot_date precisa estar em YYYY-MM-DD") from exc
    if not re.fullmatch(r"[0-9a-f]{64}", census_sha256):
        raise ValueError("census_sha256 precisa ser SHA-256 hexadecimal")
    if len(set(selected_issue_ids)) != len(selected_issue_ids):
        raise ValueError("Manifesto contém issue_id selecionado repetido")

    selected = set(selected_issue_ids)
    selected_bases = {base for issue_id in selected if (base := _selected_base(issue_id))}
    parsed = [_edition_fields(row, index) for index, row in enumerate(editions)]
    base_counts = Counter(row["base_identity"] for row in parsed)
    hash_bases: dict[str, set[tuple[str, date]]] = defaultdict(set)
    for row in parsed:
        for portal_hash in row["portal_hashes"]:
            hash_bases[portal_hash].add(row["base_identity"])
    shared_hashes = {value for value, bases in hash_bases.items() if len(bases) > 1}

    ambiguous_duplicates = 0
    ambiguous_shared_hash = 0
    no_hash = 0
    eligible: list[dict[str, Any]] = []
    for row in parsed:
        base = row["base_identity"]
        hashes = row["portal_hashes"]
        if base_counts[base] > 1:
            ambiguous_duplicates += 1
            continue
        if any(value in shared_hashes for value in hashes):
            ambiguous_shared_hash += 1
            continue
        if base in selected_bases:
            continue
        if not hashes:
            no_hash += 1
            continue
        issue_id = f"alepi:{row['year']}:{row['number']}:{row['publication_date']}:0"
        if issue_id in selected:
            continue
        eligible.append(
            {
                "issue_id": issue_id,
                "year": row["year"],
                "number": row["number"],
                "publication_date": row["publication_date"],
                "portal_hashes": hashes,
                "historical_source_index": row["source_index"],
                "confirmation_status": "requires_current_session_confirmation",
                "page_count": "unavailable",
                "largest_or_smallest": "unavailable",
                "publication_type": "unverified",
                "intentional_type_label": "unavailable",
            }
        )

    candidates = _balanced_order(eligible, seed, limit)
    return {
        "schema_version": 1,
        "purpose": "historical_snapshot_proposal_only",
        "historical_snapshot_date": snapshot_date.isoformat(),
        "census_sha256": census_sha256,
        "seed": seed,
        "limit": limit,
        "selected_issue_count": len(selected_issue_ids),
        "candidate_count": len(candidates),
        "eligible_not_proposed_count": max(0, len(eligible) - len(candidates)),
        "shortfall_to_limit": max(0, limit - len(candidates)),
        "ambiguous_duplicate_rows_withheld": ambiguous_duplicates,
        "ambiguous_shared_portal_hash_rows_withheld": ambiguous_shared_hash,
        "rows_without_portal_hash_withheld": no_hash,
        "selection_method": "sha256-seeded deterministic order, round-robin by year",
        "gaps": {
            "current_session_identity_confirmation": "required for every candidate",
            "page_count": "unavailable from census metadata",
            "largest_smallest": "unavailable without complete page counts",
            "publication_type": "unverified; requires document review",
            "intentional_type_labels": "unavailable without human-confirmed labels",
        },
        "candidates": candidates,
    }


def _atomic_json_write(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, delete=False
    ) as handle:
        temporary = Path(handle.name)
        handle.write(encoded)
        handle.flush()
    temporary.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--census", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--historical-snapshot-date", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--seed", type=int, default=20261215)
    parser.add_argument("--limit", type=int, default=30)
    args = parser.parse_args()

    editions, census_sha256 = _load_editions(args.census)
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    selected = manifest.get("selection_issue_ids")
    if not isinstance(selected, list) or not all(isinstance(item, str) for item in selected):
        raise ValueError("Manifesto precisa conter selection_issue_ids como lista textual")
    proposal = build_proposal(
        editions,
        selected,
        census_sha256=census_sha256,
        historical_snapshot_date=args.historical_snapshot_date,
        seed=args.seed,
        limit=args.limit,
    )
    _atomic_json_write(args.output, proposal)
    print(
        f"Candidatos propostos: {proposal['candidate_count']}; "
        f"ambíguos por edição/hash: {proposal['ambiguous_duplicate_rows_withheld']}/"
        f"{proposal['ambiguous_shared_portal_hash_rows_withheld']}; "
        f"lacuna até o limite: {proposal['shortfall_to_limit']}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
