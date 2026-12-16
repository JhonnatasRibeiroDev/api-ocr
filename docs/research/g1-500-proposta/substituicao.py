"""Proposta NÃO integrada: substituição auditável de edições perdidas, dentro do mesmo ano/mês.

Função pura: recebe o manifesto e a listagem já obtida (linhas com issue_id, storage_issue_key,
publication_date, number, year, dup_seq e files). Não faz rede, não grava nada e não altera
o manifesto de entrada (trabalha em cópia).

Regras:
- Só uma edição sem nenhum PDF armazenado e com todos os arquivos em estado terminal de falha
  é considerada perdida. Ela NÃO é removida nem alterada além de `superseded_by`.
- O substituto é sempre do mesmo ano e mês e nunca estava em `selection_issue_ids`.
- Escolha determinística: menor sha256(f"{seed}|{issue_id}") entre os candidatos do estrato.
  Não reutiliza o fluxo de sorteio original (build_manifest), então é uma segunda amostragem
  reproduzível a partir da mesma semente e da mesma listagem.
- A listagem precisa ter o mesmo `source_listing_sha256` da seleção original; caso contrário
  nada é planejado (o portal mudou e a seleção não é reproduzível).
- Se o estrato não tiver candidato livre, registra uma lacuna explícita; não sorteia de outro mês.
- Idempotente: edições já substituídas não são substituídas de novo.
"""

from __future__ import annotations

import copy
import hashlib
from typing import Any

TERMINAL_LOST_STATES = frozenset({"failed_final", "source_hash_missing", "blocked"})
METHOD = "sha256(seed|issue_id) mínimo entre candidatos livres do mesmo ano e mês"


class ListingMismatch(ValueError):
    """A listagem atual não corresponde à listagem usada na seleção."""


def _stratum(issue: dict[str, Any]) -> tuple[int, int]:
    year, month, _ = str(issue["publication_date"]).split("-")
    return int(year), int(month)


def draw_key(seed: int, issue_id: str) -> str:
    return hashlib.sha256(f"{seed}|{issue_id}".encode("utf-8")).hexdigest()


def is_lost(issue: dict[str, Any]) -> bool:
    files = issue.get("files") or []
    if not files:
        return False
    if any(file.get("status") == "stored" for file in files):
        return False
    return all(file.get("status") in TERMINAL_LOST_STATES for file in files)


def plan_replacements(
    manifest: dict[str, Any],
    listing_rows: list[dict[str, Any]],
    *,
    seed: int,
    listing_sha256: str,
) -> dict[str, Any]:
    expected = manifest["source_listing"]["source_listing_sha256"]
    if listing_sha256 != expected:
        raise ListingMismatch(
            "listagem atual difere da listagem da seleção; substituição não planejada"
        )

    updated = copy.deepcopy(manifest)
    selected = set(updated.get("selection_issue_ids", []))
    used = set(selected) | {
        issue["replacement_issue_id"]
        for issue in updated["issues"]
        if issue.get("replacement_issue_id")
    }
    already_replaced = {
        issue["replacement_for"] for issue in updated["issues"] if issue.get("replacement_for")
    }
    by_id = {issue["issue_id"]: issue for issue in updated["issues"]}
    new_issues: list[dict[str, Any]] = []
    gaps: list[dict[str, Any]] = []
    replacements: list[dict[str, Any]] = []

    for issue in list(updated["issues"]):
        if issue.get("superseded_by") or issue.get("replacement_for"):
            continue
        if issue["issue_id"] in already_replaced or not is_lost(issue):
            continue
        stratum = _stratum(issue)
        candidates = [
            row
            for row in listing_rows
            if row["issue_id"] not in used and row.get("files") and _stratum(row) == stratum
        ]
        if not candidates:
            gaps.append(
                {
                    "issue_id": issue["issue_id"],
                    "stratum": f"{stratum[0]:04d}-{stratum[1]:02d}",
                    "reason": "no_unselected_candidate_in_stratum",
                }
            )
            continue
        pick = min(candidates, key=lambda row: draw_key(seed, row["issue_id"]))
        used.add(pick["issue_id"])
        new_issue = {
            "issue_id": pick["issue_id"],
            "storage_issue_key": pick["storage_issue_key"],
            "number": pick["number"],
            "publication_date": pick["publication_date"],
            "year": pick["year"],
            "dup_seq": pick["dup_seq"],
            "selection_reason": "replacement_same_year_month",
            "replacement_for": issue["issue_id"],
            "status": "pending",
            "files": [
                {
                    "original_filename": file["name"],
                    "portal_hash": file["portal_hash"],
                    "status": "pending",
                }
                for file in pick["files"]
            ],
        }
        new_issues.append(new_issue)
        # A edição perdida permanece com seus arquivos e falhas; só ganha o ponteiro.
        by_id[issue["issue_id"]]["superseded_by"] = pick["issue_id"]
        by_id[issue["issue_id"]]["replacement_issue_id"] = pick["issue_id"]
        replacements.append({"lost": issue["issue_id"], "replacement": pick["issue_id"]})

    updated["issues"].extend(new_issues)
    updated["replacement_plan"] = {
        "method": METHOD,
        "seed": seed,
        "source_listing_sha256": listing_sha256,
        "replacements": replacements,
        "gaps": gaps,
    }
    return {"manifest": updated, "new_issues": new_issues, "gaps": gaps}
