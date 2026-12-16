import json
from datetime import date, timedelta
from pathlib import Path

from app.modules.extract.study import (
    EditionMetadata,
    analyze_manifest,
    build_manifest,
    load_catalog,
    render_report,
    run_study,
)
from tests.extract.test_pdf_engine import make_pdf

REAL_PDF = Path(__file__).resolve().parents[3] / "pdf-diario-oficial.pdf"


def make_catalog_entries(count: int) -> list[EditionMetadata]:
    start = date(2026, 1, 1)
    return [
        EditionMetadata(
            issue_id=f"alepi:{2023 + index % 4}:{index + 1}:{start + timedelta(days=index)}",
            number=str(index + 1),
            publication_date=start + timedelta(days=index),
            page_count=10 + index,
            file_size_bytes=1000 + index * 100,
            selection_tags=("human_supplied_tag",) if index >= count - 80 else (),
        )
        for index in range(count)
    ]


def test_manifest_is_deterministic_stratified_and_preserves_only_supplied_tags():
    records = make_catalog_entries(140)
    as_of = date(2026, 6, 1)
    first = build_manifest(records, as_of=as_of, seed=4242)
    second = build_manifest(records, as_of=as_of, seed=4242)
    changed_seed = build_manifest(records, as_of=as_of, seed=4243)

    assert first == second
    assert first["catalog_sha256"] == second["catalog_sha256"]
    assert first["selection_metadata_sha256"] == second["selection_metadata_sha256"]
    assert first["selected_count"] == 100
    assert [entry["issue_id"] for entry in first["items"]] != [
        entry["issue_id"] for entry in changed_seed["items"]
    ]
    assert all(entry["selection_tags"] in ([], ["human_supplied_tag"]) for entry in first["items"])
    assert first["selection_targets"]["random_stratified_year_month_size_tertile"]["selected"] == 60
    assert first["selection_targets"]["largest_page_count"]["selected"] == 15
    assert first["selection_targets"]["smallest_page_count"]["selected"] == 5
    assert first["selection_targets"]["recent_three_months"]["selected"] == 10
    assert first["selection_targets"]["curated_intent_tags"]["selected"] == 10
    random_items = [
        entry
        for entry in first["items"]
        if entry["selection_reason"] == "random_stratified_year_month_size_tertile"
    ]
    assert {entry["size_tertile"] for entry in random_items} == {0, 1, 2}


def test_underfilled_catalog_reports_missing_slots_without_fabricating_metadata(tmp_path):
    records = [
        EditionMetadata(
            issue_id="one-known-issue",
            number="229",
            publication_date=date(2026, 12, 2),
        ),
        EditionMetadata(issue_id="one-metadata-poor-issue"),
    ]
    manifest = build_manifest(records, as_of=date(2026, 12, 15), seed=7)
    analyzed = analyze_manifest(manifest, catalog_base=tmp_path)
    report = render_report(analyzed)

    assert manifest["selected_count"] == 2
    assert (
        manifest["selection_targets"]["random_stratified_year_month_size_tertile"]["shortfall"]
        == 59
    )
    assert any(item["issue_id"] == "one-metadata-poor-issue" for item in manifest["items"])
    assert "ano ausente" in report
    assert "PDF local ausente" in report
    assert "nenhum tipo documental foi inferido" in report
    assert "não aprova o gate G1" in report
    assert "as_of" in report


def test_local_reference_pdf_analysis_records_hash_and_page_text_counts_only(tmp_path):
    catalog_path = tmp_path / "catalog.json"
    catalog_path.write_text(
        json.dumps(
            {
                "editions": [
                    {
                        "issue_id": "alepi:2026:229:2026-12-02",
                        "number": "229",
                        "publication_date": "2026-12-02",
                        "pdf_path": str(REAL_PDF),
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    manifest = run_study(catalog_path, as_of=date(2026, 12, 15), seed=20261215)
    item = manifest["items"][0]
    analysis = item["analysis"]
    assert analysis["status"] == "analyzed"
    assert analysis["page_count"] == 11
    assert analysis["sha256"]
    assert len(analysis["pages"]) == 11
    assert all(page["has_text_layer"] for page in analysis["pages"])
    assert analysis["pages"][0]["text_char_count"] > 0
    assert "text" not in analysis
    assert all("text" not in page for page in analysis["pages"])


def test_synthetic_local_pdf_detects_text_and_empty_page_candidates(tmp_path):
    pdf_path = tmp_path / "sample.pdf"
    pdf_path.write_bytes(make_pdf(["synthetic text", ""]))
    manifest = build_manifest(
        [
            EditionMetadata(
                issue_id="synthetic",
                number="1",
                publication_date=date(2025, 1, 1),
                pdf_path=pdf_path.name,
            )
        ],
        as_of=date(2025, 1, 1),
        catalog_base=tmp_path,
        seed=1,
    )
    analyzed = analyze_manifest(manifest, catalog_base=tmp_path)
    analysis = analyzed["items"][0]["analysis"]
    assert analysis["page_count"] == 2
    assert analysis["pages"][0]["has_text_layer"] is True
    assert analysis["pages"][1]["has_text_layer"] is False
    assert analysis["possible_scanned_pages"] == [2]
    assert analyzed["analysis_summary"]["possible_scan_pages_no_extracted_text"] == 1


def test_catalog_loader_resolves_dates_and_refuses_duplicate_ids(tmp_path):
    catalog = tmp_path / "catalog.json"
    catalog.write_text(
        json.dumps(
            {
                "editions": [
                    {
                        "issue_id": "issue-1",
                        "number": "001",
                        "publication_date": "2026-01-02",
                        "selection_tags": ["human-tag"],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    loaded = load_catalog(catalog)
    assert loaded[0].publication_date == date(2026, 1, 2)
    assert loaded[0].selection_tags == ("human-tag",)

    catalog.write_text(json.dumps([{"issue_id": "same"}, {"issue_id": "same"}]), encoding="utf-8")
    try:
        load_catalog(catalog)
    except ValueError as exc:
        assert "duplicado" in str(exc)
    else:
        raise AssertionError("IDs duplicados devem ser rejeitados")
