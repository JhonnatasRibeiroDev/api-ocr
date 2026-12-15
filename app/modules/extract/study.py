"""Reproducible local sampling and descriptive analysis for the G1 study.

This module consumes an explicitly supplied edition catalog. It never contacts
the portal, writes to the database, or assigns publication labels.
"""

from __future__ import annotations

import hashlib
import json
import random
from calendar import monthrange
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import Any

from app.modules.extract.parsing import PdfLimitError, Pypdfium2Engine

RANDOM_STRATIFIED_COUNT = 60
LARGEST_COUNT = 15
SMALLEST_COUNT = 5
RECENT_COUNT = 10
INTENTIONAL_COUNT = 10
SAMPLE_TARGET = (
    RANDOM_STRATIFIED_COUNT + LARGEST_COUNT + SMALLEST_COUNT + RECENT_COUNT + INTENTIONAL_COUNT
)
SELECTION_TARGETS = {
    "random_stratified_year_month_size_tertile": RANDOM_STRATIFIED_COUNT,
    "largest_page_count": LARGEST_COUNT,
    "smallest_page_count": SMALLEST_COUNT,
    "recent_three_months": RECENT_COUNT,
    "curated_intent_tags": INTENTIONAL_COUNT,
}


@dataclass(frozen=True)
class EditionMetadata:
    """Only source metadata explicitly supplied by the local catalog."""

    issue_id: str
    number: str | None = None
    publication_date: date | None = None
    year: int | None = None
    pdf_path: str | None = None
    file_size_bytes: int | None = None
    page_count: int | None = None
    selection_tags: tuple[str, ...] = ()

    @property
    def effective_year(self) -> int | None:
        return (
            self.year
            if self.year is not None
            else (self.publication_date.year if self.publication_date else None)
        )


def load_catalog(path: Path) -> list[EditionMetadata]:
    """Load a JSON array or ``{"editions": [...]}`` catalog without inference."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Não foi possível ler o catálogo JSON: {path}") from exc
    entries = payload.get("editions") if isinstance(payload, dict) else payload
    if not isinstance(entries, list):
        raise ValueError("Catálogo deve ser uma lista JSON ou objeto com 'editions'")

    editions: list[EditionMetadata] = []
    seen_ids: set[str] = set()
    for index, item in enumerate(entries):
        if not isinstance(item, dict) or not isinstance(item.get("issue_id"), str):
            raise ValueError(f"Registro {index} precisa de issue_id textual")
        issue_id = item["issue_id"].strip()
        if not issue_id or issue_id in seen_ids:
            raise ValueError(f"issue_id ausente ou duplicado no registro {index}")
        seen_ids.add(issue_id)
        raw_date = item.get("publication_date")
        try:
            publication_date = date.fromisoformat(raw_date) if raw_date else None
        except (TypeError, ValueError) as exc:
            raise ValueError(f"publication_date inválida no registro {issue_id}") from exc
        raw_tags = item.get("selection_tags", [])
        if not isinstance(raw_tags, list) or any(not isinstance(tag, str) for tag in raw_tags):
            raise ValueError(f"selection_tags deve ser lista de textos em {issue_id}")
        for field_name in ("year", "file_size_bytes", "page_count"):
            value = item.get(field_name)
            if value is not None and (isinstance(value, bool) or not isinstance(value, int)):
                raise ValueError(f"{field_name} deve ser inteiro em {issue_id}")
            if value is not None and value < (1 if field_name in {"year", "page_count"} else 0):
                raise ValueError(f"{field_name} fora do intervalo em {issue_id}")
        editions.append(
            EditionMetadata(
                issue_id=issue_id,
                number=_optional_text(item.get("number"), "number", issue_id),
                publication_date=publication_date,
                year=item.get("year"),
                pdf_path=_optional_text(item.get("pdf_path"), "pdf_path", issue_id),
                file_size_bytes=item.get("file_size_bytes"),
                page_count=item.get("page_count"),
                selection_tags=tuple(sorted(set(tag.strip() for tag in raw_tags if tag.strip()))),
            )
        )
    return editions


def build_manifest(
    editions: list[EditionMetadata],
    *,
    as_of: date,
    seed: int = 20261215,
    catalog_base: Path = Path.cwd(),
) -> dict[str, Any]:
    """Build disjoint quota strata with deterministic selection and shortfalls."""
    if seed < 0:
        raise ValueError("seed deve ser não negativo")
    if len({edition.issue_id for edition in editions}) != len(editions):
        raise ValueError("issue_id deve ser único")

    prepared = [_prepare_metadata(item, catalog_base) for item in editions]
    _assign_size_tertiles(prepared)
    rng = random.Random(seed)
    selected: list[tuple[dict[str, Any], str]] = []
    selected_ids: set[str] = set()
    actual_targets: dict[str, int] = {}

    intentional_pool = sorted(
        (item for item in prepared if item["selection_tags"]),
        key=lambda item: (item["selection_tags"], item["issue_id"]),
    )
    rng.shuffle(intentional_pool)
    intentional = intentional_pool[:INTENTIONAL_COUNT]
    actual_targets["curated_intent_tags"] = len(intentional)
    for item in intentional:
        selected.append((item, "curated_intent_tags"))
        selected_ids.add(item["issue_id"])

    recent_pool = _recent_editions(prepared, as_of)
    recent = [item for item in recent_pool if item["issue_id"] not in selected_ids][:RECENT_COUNT]
    actual_targets["recent_three_months"] = len(recent)
    for item in recent:
        selected.append((item, "recent_three_months"))
        selected_ids.add(item["issue_id"])

    largest = sorted(
        (
            item
            for item in prepared
            if item["selection_page_count"] is not None and item["issue_id"] not in selected_ids
        ),
        key=lambda item: (-item["selection_page_count"], item["issue_id"]),
    )[:LARGEST_COUNT]
    actual_targets["largest_page_count"] = len(largest)
    for item in largest:
        selected.append((item, "largest_page_count"))
        selected_ids.add(item["issue_id"])

    smallest = sorted(
        (
            item
            for item in prepared
            if item["selection_page_count"] is not None and item["issue_id"] not in selected_ids
        ),
        key=lambda item: (item["selection_page_count"], item["issue_id"]),
    )[:SMALLEST_COUNT]
    actual_targets["smallest_page_count"] = len(smallest)
    for item in smallest:
        selected.append((item, "smallest_page_count"))
        selected_ids.add(item["issue_id"])

    random_pool = [item for item in prepared if item["issue_id"] not in selected_ids]
    random_count = min(RANDOM_STRATIFIED_COUNT, len(random_pool))
    actual_targets["random_stratified_year_month_size_tertile"] = random_count
    for item in _random_stratified(random_pool, random_count, rng):
        selected.append((item, "random_stratified_year_month_size_tertile"))
        selected_ids.add(item["issue_id"])

    items = []
    for item, reason in selected:
        items.append(
            {
                **{
                    key: item[key]
                    for key in (
                        "issue_id",
                        "number",
                        "publication_date",
                        "year",
                        "effective_year",
                        "pdf_path",
                        "local_pdf_status",
                        "effective_file_size_bytes",
                        "catalog_page_count",
                        "selection_page_count",
                        "selection_page_count_source",
                        "selection_page_count_error",
                        "selection_tags",
                        "size_tertile",
                    )
                },
                "selection_reason": reason,
            }
        )

    catalog_digest = _catalog_sha256(editions)
    return {
        "schema_version": 1,
        "seed": seed,
        "selection_method": "g1_disjoint_quotas_v1",
        "catalog_sha256": catalog_digest,
        "selection_metadata_sha256": _selection_metadata_sha256(prepared),
        "catalog_record_count": len(editions),
        "catalog_gaps": _catalog_gaps(prepared),
        "available_years": sorted(
            {item["effective_year"] for item in prepared if item["effective_year"] is not None}
        ),
        "sample_target": SAMPLE_TARGET,
        "selected_count": len(items),
        "as_of": as_of.isoformat(),
        "recent_cutoff": _subtract_months(as_of, 3).isoformat(),
        "selection_targets": {
            category: {
                "requested": SELECTION_TARGETS[category],
                "selected": actual_targets.get(category, 0),
                "shortfall": SELECTION_TARGETS[category] - actual_targets.get(category, 0),
            }
            for category in SELECTION_TARGETS
        },
        "items": items,
    }


def analyze_manifest(
    manifest: dict[str, Any],
    *,
    catalog_base: Path = Path.cwd(),
    max_pdf_bytes: int = 50 * 1024 * 1024,
    max_pages: int = 2_000,
    max_page_chars: int = 2_000_000,
) -> dict[str, Any]:
    """Analyze only selected local files; save counts and hashes, never text."""
    result = json.loads(json.dumps(manifest))
    for item in result["items"]:
        item["analysis"] = _analyze_item(
            item,
            catalog_base=catalog_base,
            max_pdf_bytes=max_pdf_bytes,
            max_pages=max_pages,
            max_page_chars=max_page_chars,
        )
    result["analysis_summary"] = summarize_analysis(result["items"])
    return result


def summarize_analysis(items: list[dict[str, Any]]) -> dict[str, Any]:
    analyzed = [item["analysis"] for item in items if item.get("analysis")]
    pages = [page for analysis in analyzed for page in analysis.get("pages", [])]
    candidates = [page for page in pages if not page["has_text_layer"]]
    statuses: dict[str, int] = {}
    for analysis in analyzed:
        status = analysis["status"]
        statuses[status] = statuses.get(status, 0) + 1
    return {
        "selected_count": len(items),
        "local_pdfs_analyzed": statuses.get("analyzed", 0),
        "missing_local_pdf": statuses.get("missing_local_pdf", 0),
        "analysis_failures": sum(
            count
            for status, count in statuses.items()
            if status not in {"analyzed", "missing_local_pdf"}
        ),
        "page_count": len(pages),
        "pages_with_text": sum(page["has_text_layer"] for page in pages),
        "possible_scan_pages_no_extracted_text": len(candidates),
        "empty_text_page_numbers": [page["page_number"] for page in candidates],
        "text_characters_total": sum(page["text_char_count"] for page in pages),
    }


def render_report(manifest: dict[str, Any]) -> str:
    """Render a factual Markdown status report, including unresolved G1 inputs."""
    summary = manifest.get("analysis_summary", summarize_analysis(manifest["items"]))
    lines = [
        "# Estudo exploratório G1: execução reproduzível",
        "",
        "> Status: parcial. Este relatório descreve somente o catálogo e os PDFs locais fornecidos; não aprova o gate G1.",
        "",
        "## Execução",
        "",
        f"- Semente: `{manifest['seed']}`.",
        f"- Data de referência (`as_of`): `{manifest['as_of']}`; início da janela recente: `{manifest['recent_cutoff']}`.",
        f"- Catálogo: {manifest['catalog_record_count']} registros; SHA-256 `{manifest['catalog_sha256']}`.",
        f"- Hash do snapshot de metadados usado na seleção: `{manifest['selection_metadata_sha256']}`.",
        f"- Anos disponíveis: {', '.join(str(year) for year in manifest['available_years']) or 'nenhum'}.",
        f"- Lacunas no catálogo completo: número ausente {manifest['catalog_gaps']['number_missing']}; data ausente {manifest['catalog_gaps']['date_missing']}; ano ausente {manifest['catalog_gaps']['year_missing']}; caminho/PDF local ausente {manifest['catalog_gaps']['local_pdf_unavailable']}; contagem de páginas indisponível {manifest['catalog_gaps']['page_count_unavailable']}.",
        f"- Amostra selecionada: {manifest['selected_count']} de {manifest['sample_target']} alvos.",
        f"- PDFs locais analisados: {summary['local_pdfs_analyzed']}; ausentes: {summary['missing_local_pdf']}; falhas de análise: {summary['analysis_failures']}.",
        f"- Páginas: {summary['page_count']}; com texto extraído: {summary['pages_with_text']}; sem texto extraído: {summary['possible_scan_pages_no_extracted_text']}.",
        f"- Caracteres extraídos no total: {summary['text_characters_total']} (o texto integral não é gravado neste relatório nem manifesto).",
        "",
        "## Cobertura das cotas propostas",
        "",
        "| Estrato | Alvo | Selecionado | Lacuna |",
        "|---|---:|---:|---:|",
    ]
    for category, target in manifest["selection_targets"].items():
        lines.append(
            f"| `{category}` | {target['requested']} | {target['selected']} | {target['shortfall']} |"
        )
    lines.extend(["", "## Dados ausentes e limites desta execução", ""])
    missing = _missing_data(manifest)
    if not missing:
        lines.append("- Nenhuma ausência detectada nos campos verificados do catálogo.")
    else:
        lines.extend(f"- {entry}" for entry in missing)
    lines.extend(
        [
            "",
            "## Decisões humanas pendentes para G1",
            "",
            "- Classificar e rotular manualmente publicações em pelo menos 30 edições; nenhuma taxonomia ou rótulo é produzido por esta ferramenta.",
            "- Inspecionar formatos, banners, tabelas e identificadores; os contadores de texto não são métricas de acurácia nem determinam presença semântica.",
            "- Comparar pypdfium2 com pdfplumber/pdfminer e, conforme ADR-0007, benchmark opcional de PyMuPDF sob revisão de licença; esta execução não escolhe engine.",
            "- Confirmar taxa de downloads/Bronze com a coleta integrada, atualizar schema 1.0 e tomar a decisão formal do ADR-0007.",
            "- Páginas sem texto extraído são apenas candidatas a OCR; não foi executado OCR nem verificado visualmente se são digitalizadas.",
            "",
            "## Reexecução",
            "",
            "Forneça um catálogo JSON local com `issue_id`, metadados conhecidos e `pdf_path` (caminho relativo ao catálogo ou absoluto), então execute:",
            "",
            "```sh",
            "python -m scripts.study_sample --catalog catalog.json --manifest sample-manifest.json --report study-report.md --as-of 2026-12-15 --seed 20261215",
            "```",
            "",
            "O catálogo não é baixado nem alterado. O manifesto inclui o hash do catálogo, semente, método, justificativas de seleção, metadados disponíveis, SHA-256 dos PDFs analisados, resumo por página e lacunas de cota.",
            "",
        ]
    )
    return "\n".join(lines)


def run_study(catalog_path: Path, *, as_of: date, seed: int = 20261215) -> dict[str, Any]:
    editions = load_catalog(catalog_path)
    manifest = build_manifest(editions, as_of=as_of, seed=seed, catalog_base=catalog_path.parent)
    return analyze_manifest(manifest, catalog_base=catalog_path.parent)


def _optional_text(value: Any, field: str, issue_id: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field} deve ser texto em {issue_id}")
    return value.strip() or None


def _prepare_metadata(item: EditionMetadata, catalog_base: Path) -> dict[str, Any]:
    local_path = _local_path(item.pdf_path, catalog_base) if item.pdf_path else None
    status = "not_listed" if item.pdf_path is None else "path_missing"
    local_size = None
    selection_page_count = item.page_count
    page_count_source = "catalog" if item.page_count is not None else None
    page_count_error = None
    if local_path is not None:
        try:
            if local_path.is_file():
                status = "available"
                local_size = local_path.stat().st_size
                if selection_page_count is None:
                    if local_size > 50 * 1024 * 1024:
                        raise PdfLimitError("PDF excede limite para leitura de metadados")
                    with Pypdfium2Engine(local_path.read_bytes()) as engine:
                        selection_page_count = engine.page_count
                    page_count_source = "local_pdf_engine"
        except Exception as exc:
            status = "unreadable"
            page_count_error = type(exc).__name__
    effective_size = local_size if local_size is not None else item.file_size_bytes
    return {
        "issue_id": item.issue_id,
        "number": item.number,
        "publication_date": item.publication_date.isoformat() if item.publication_date else None,
        "year": item.year,
        "effective_year": item.effective_year,
        "pdf_path": item.pdf_path,
        "local_pdf_status": status,
        "effective_file_size_bytes": effective_size,
        "catalog_page_count": item.page_count,
        "selection_page_count": selection_page_count,
        "selection_page_count_source": page_count_source,
        "selection_page_count_error": page_count_error,
        "selection_tags": list(item.selection_tags),
        "size_tertile": None,
    }


def _local_path(path: str | None, base: Path) -> Path | None:
    if path is None:
        return None
    candidate = Path(path)
    return candidate if candidate.is_absolute() else base / candidate


def _random_stratified(
    pool: list[dict[str, Any]], count: int, rng: random.Random
) -> list[dict[str, Any]]:
    if count <= 0:
        return []
    groups: dict[tuple[int | None, int | None, int | None], list[dict[str, Any]]] = {}
    for item in pool:
        pub_date = (
            date.fromisoformat(item["publication_date"]) if item["publication_date"] else None
        )
        key = (
            item["effective_year"],
            pub_date.month if pub_date else None,
            item["size_tertile"],
        )
        groups.setdefault(key, []).append(item)
    quotas = _proportional_quotas(groups, count)
    chosen: list[dict[str, Any]] = []
    for key in sorted(
        groups, key=lambda part: tuple(-1 if value is None else value for value in part)
    ):
        group = sorted(groups[key], key=lambda item: item["issue_id"])
        rng.shuffle(group)
        chosen.extend(group[: quotas[key]])
    return chosen


def _assign_size_tertiles(prepared: list[dict[str, Any]]) -> None:
    known_sizes = sorted(
        (item for item in prepared if item["effective_file_size_bytes"] is not None),
        key=lambda item: (item["effective_file_size_bytes"], item["issue_id"]),
    )
    for rank, item in enumerate(known_sizes):
        item["size_tertile"] = min(2, (rank * 3) // len(known_sizes))


def _proportional_quotas(
    groups: dict[tuple[int | None, int | None, int | None], list[dict[str, Any]]], count: int
) -> dict[tuple[int | None, int | None, int | None], int]:
    total = sum(len(group) for group in groups.values())
    count = min(count, total)
    exact = {key: count * len(group) / total for key, group in groups.items()}
    quotas = {key: min(len(groups[key]), int(value)) for key, value in exact.items()}
    remaining = count - sum(quotas.values())
    order = sorted(
        groups,
        key=lambda key: (
            -(exact[key] - int(exact[key])),
            tuple(-1 if value is None else value for value in key),
        ),
    )
    while remaining:
        progressed = False
        for key in order:
            if quotas[key] < len(groups[key]):
                quotas[key] += 1
                remaining -= 1
                progressed = True
                if not remaining:
                    break
        if not progressed:
            break
    return quotas


def _recent_editions(prepared: list[dict[str, Any]], as_of: date) -> list[dict[str, Any]]:
    cutoff = _subtract_months(as_of, 3)
    return sorted(
        (
            item
            for item in prepared
            if item["publication_date"]
            and cutoff <= date.fromisoformat(item["publication_date"]) <= as_of
        ),
        key=lambda item: (
            -date.fromisoformat(item["publication_date"]).toordinal(),
            item["issue_id"],
        ),
    )


def _subtract_months(value: date, months: int) -> date:
    month_index = value.year * 12 + value.month - 1 - months
    year, zero_based_month = divmod(month_index, 12)
    month = zero_based_month + 1
    day = min(value.day, monthrange(year, month)[1])
    return date(year, month, day)


def _analyze_item(
    item: dict[str, Any],
    *,
    catalog_base: Path,
    max_pdf_bytes: int,
    max_pages: int,
    max_page_chars: int,
) -> dict[str, Any]:
    path = _local_path(item["pdf_path"], catalog_base)
    try:
        if path is None or not path.is_file():
            return {"status": "missing_local_pdf", "pages": [], "possible_scanned_pages": []}
        file_size = path.stat().st_size
        if file_size > max_pdf_bytes:
            raise PdfLimitError(f"PDF excede o limite de {max_pdf_bytes} bytes")
        pdf_bytes = path.read_bytes()
        sha256 = hashlib.sha256(pdf_bytes).hexdigest()
        with Pypdfium2Engine(
            pdf_bytes,
            max_pdf_bytes=max_pdf_bytes,
            max_pages=max_pages,
            max_page_chars=max_page_chars,
        ) as engine:
            pages = []
            for index in range(engine.page_count):
                text = engine.page_text(index)
                pages.append(
                    {
                        "page_number": index + 1,
                        "text_char_count": len(text),
                        "has_text_layer": bool(text.strip()),
                    }
                )
        no_text = [page["page_number"] for page in pages if not page["has_text_layer"]]
        expected_count = item.get("catalog_page_count")
        return {
            "status": "analyzed",
            "sha256": sha256,
            "file_size_bytes": file_size,
            "page_count": len(pages),
            "catalog_page_count": expected_count,
            "page_count_matches_catalog": (
                None if expected_count is None else expected_count == len(pages)
            ),
            "pages": pages,
            "possible_scanned_pages": no_text,
        }
    except Exception as exc:
        return {
            "status": "failed",
            "error_code": type(exc).__name__,
            "pages": [],
            "possible_scanned_pages": [],
        }


def _catalog_sha256(editions: list[EditionMetadata]) -> str:
    serialized = []
    for edition in sorted(editions, key=lambda item: item.issue_id):
        value = asdict(edition)
        value["publication_date"] = (
            edition.publication_date.isoformat() if edition.publication_date else None
        )
        value["selection_tags"] = list(edition.selection_tags)
        serialized.append(value)
    canonical = json.dumps(serialized, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _selection_metadata_sha256(prepared: list[dict[str, Any]]) -> str:
    fields = (
        "issue_id",
        "publication_date",
        "effective_year",
        "effective_file_size_bytes",
        "selection_page_count",
        "selection_tags",
        "size_tertile",
        "local_pdf_status",
    )
    snapshot = [
        {field: item[field] for field in fields}
        for item in sorted(prepared, key=lambda row: row["issue_id"])
    ]
    canonical = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _catalog_gaps(prepared: list[dict[str, Any]]) -> dict[str, int]:
    return {
        "number_missing": sum(not item["number"] for item in prepared),
        "date_missing": sum(not item["publication_date"] for item in prepared),
        "year_missing": sum(item["effective_year"] is None for item in prepared),
        "local_pdf_unavailable": sum(item["local_pdf_status"] != "available" for item in prepared),
        "page_count_unavailable": sum(item["selection_page_count"] is None for item in prepared),
        "local_pdf_unreadable": sum(item["local_pdf_status"] == "unreadable" for item in prepared),
    }


def _missing_data(manifest: dict[str, Any]) -> list[str]:
    missing: list[str] = []
    gaps = manifest["catalog_gaps"]
    for key, label in (
        ("number_missing", "número"),
        ("date_missing", "data de publicação"),
        ("year_missing", "ano"),
        ("local_pdf_unavailable", "PDF local/caminho"),
        ("page_count_unavailable", "contagem de páginas"),
    ):
        if gaps[key]:
            missing.append(f"Catálogo completo: {gaps[key]} registros sem {label} disponível.")
    for item in manifest["items"]:
        if not item["number"]:
            missing.append(f"{item['issue_id']}: número de edição ausente no catálogo.")
        if not item["publication_date"]:
            missing.append(f"{item['issue_id']}: data de publicação ausente no catálogo.")
        if not item["effective_year"]:
            missing.append(f"{item['issue_id']}: ano ausente no catálogo.")
        if not item["pdf_path"] or item["local_pdf_status"] != "available":
            missing.append(f"{item['issue_id']}: PDF local ausente ou caminho não disponível.")
        if item.get("selection_page_count_error"):
            missing.append(
                f"{item['issue_id']}: contagem de páginas para estratificação falhou "
                f"({item['selection_page_count_error']})."
            )
        analysis = item.get("analysis", {})
        if analysis.get("status") == "failed":
            missing.append(
                f"{item['issue_id']}: análise falhou ({analysis.get('error_code', 'erro desconhecido')})."
            )
        if analysis.get("page_count_matches_catalog") is False:
            missing.append(f"{item['issue_id']}: contagem de páginas diverge do catálogo.")
    for category, target in manifest["selection_targets"].items():
        if target["shortfall"]:
            missing.append(
                f"Estrato {category}: faltam {target['shortfall']} de {target['requested']} slots."
            )
    if not any(item["selection_tags"] for item in manifest["items"]):
        missing.append(
            "Não há tags intencionais fornecidas por humanos; nenhum tipo documental foi inferido para preencher essa cota."
        )
    return missing
