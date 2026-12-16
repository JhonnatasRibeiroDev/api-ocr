from __future__ import annotations

import json
import hashlib

import pytest

from scripts.prepare_g1_review import (
    PageCandidate,
    build_review_manifest,
    extract_type_suggestions,
    scan_local_pdfs,
    select_edition_groups,
)


def _page(year: int, number: str, page: int, types: tuple[str, ...] = ()) -> PageCandidate:
    issue_number = int(number)
    month = (issue_number - 1) % 12 + 1
    day = issue_number % 28 + 1
    date = f"{year}-{month:02d}-{day:02d}"
    return PageCandidate(
        source="alepi",
        edition_id=f"alepi:{year}:{number}:{date}:0",
        year=year,
        number=number,
        publication_date=date,
        pdf_sha256=f"{int(number):064x}",
        page_number=page,
        type_suggestions=types,
    )


def test_type_suggestions_use_catalog_codes_without_keeping_text() -> None:
    suggestions = extract_type_suggestions("PUBLICAÇÃO DO CONTRATO E TERMO ADITIVO AO CONTRATO")

    assert "contract_extract" in suggestions
    assert "contract_amendment" in suggestions
    assert "publication_type" not in suggestions


def test_selection_is_repeatable_and_spreads_distinct_editions_by_year_and_type() -> None:
    pages = []
    for year in (2013, 2026):
        for number in ("001", "002", "003"):
            for page in (1, 2):
                code = "contract_extract" if page == 1 else "procurement_notice"
                pages.append(_page(year, number, page, (code,)))

    first = select_edition_groups(pages, target=6, seed=42)
    second = select_edition_groups(pages, target=6, seed=42)

    assert first == second
    assert len(first) == 6
    assert len({edition[0].edition_id for edition in first}) == 6
    assert {edition[0].year for edition in first} == {2013, 2026}
    assert {code for edition in first for page in edition for code in page.type_suggestions} == {
        "contract_extract",
        "procurement_notice",
    }


def test_selection_balances_year_month_size_and_types_without_reusing_editions() -> None:
    pages = []
    for year in (2013, 2026):
        for issue_number in range(1, 21):
            number = f"{issue_number:03d}"
            code = "contract_extract" if issue_number % 2 else "procurement_notice"
            for page_number in range(1, issue_number % 4 + 2):
                pages.append(_page(year, number, page_number, (code,)))

    selected = select_edition_groups(pages, target=30, seed=7)
    editions = [group[0].edition_id for group in selected]
    by_year: dict[int, int] = {}
    by_month: dict[str, int] = {}
    by_type = set()
    for edition in selected:
        first = edition[0]
        by_year[first.year] = by_year.get(first.year, 0) + 1
        month = first.publication_date[:7]
        by_month[month] = by_month.get(month, 0) + 1
        by_type.update(code for page in edition for code in page.type_suggestions)

    assert len(editions) == len(set(editions)) == 30
    assert by_year == {2013: 15, 2026: 15}
    assert max(by_month.values()) <= 2
    assert by_type == {"contract_extract", "procurement_notice"}


def test_multiple_page_refs_do_not_inflate_distinct_edition_count() -> None:
    pages = [
        _page(2026, "001", 1, ("contract_extract",)),
        _page(2026, "001", 2, ("procurement_notice",)),
    ]
    manifest = build_review_manifest(
        pages,
        {"pdf_count": 1, "page_count": 2, "sha256": "a" * 64},
        target=30,
    )

    assert manifest["selection_unit"].startswith("distinct edition")
    assert manifest["candidate_count"] == 1
    assert manifest["candidate_shortfall_editions"] == 29
    assert manifest["unique_editions_in_candidates"] == 1
    assert manifest["candidate_page_reference_count"] == 2
    assert len(manifest["candidates"]) == 1
    assert len(manifest["candidates"][0]["page_references"]) == 2
    assert manifest["reviewed_edition_count"] == 0
    assert manifest["review_status"] == "pending_human"
    assert manifest["g1_labeled_edition_shortfall"] == 30
    for candidate in manifest["candidates"]:
        labels = candidate["human_labels"]
        assert labels["status"] == "pending_human"
        assert labels["publication_type"] == {"value": None, "status": "pending_human"}
        assert labels["page_start"]["status"] == "pending_human"
        assert all(
            field["value"] is None and field["status"] == "pending_human"
            for field in labels["fields"].values()
        )
        assert all(
            reference["candidate_type_suggestions"]["status"] == "pending_human_confirmation"
            for reference in candidate["page_references"]
        )
    serialized = json.dumps(manifest)
    assert '"text"' not in serialized


def test_manifest_refresh_preserves_human_review_and_adds_distinct_editions() -> None:
    pages = [
        _page(2026, "001", 1, ("contract_extract",)),
        _page(2026, "002", 1, ("contract_amendment",)),
        _page(2013, "003", 1, ("administrative_act",)),
        _page(2013, "003", 2, ("appointment",)),
    ]
    previous = build_review_manifest(pages[:1], {"sha256": "snapshot-old"}, target=1)
    reviewed_candidate = previous["candidates"][0]
    reviewed_candidate["human_labels"]["status"] = "human_reviewed"
    reviewed_candidate["human_labels"]["publication_type"] = {
        "value": "contract_extract",
        "status": "human_reviewed",
    }
    reviewed_candidate["human_labels"]["page_start"] = {
        "value": 1,
        "status": "human_reviewed",
    }

    refreshed = build_review_manifest(
        pages,
        {"sha256": "snapshot-current"},
        target=3,
        seed=5,
        previous_manifest=previous,
    )

    assert refreshed["candidate_count"] == 3
    assert refreshed["unique_editions_in_candidates"] == 3
    assert len({candidate["edition_id"] for candidate in refreshed["candidates"]}) == 3
    assert len({candidate["candidate_id"] for candidate in refreshed["candidates"]}) == 3
    assert refreshed["candidates"][0]["human_labels"] == reviewed_candidate["human_labels"]
    assert refreshed["reviewed_edition_count"] == 1
    assert refreshed["g1_labeled_edition_shortfall"] == 29
    assert refreshed["review_status"] == "pending_human"
    assert all(
        candidate["human_labels"]["status"] == "pending_human"
        for candidate in refreshed["candidates"][1:]
    )


def test_manifest_refresh_rejects_stale_hash_or_page_reference() -> None:
    pages = [_page(2026, "001", 1, ("contract_extract",))]
    previous = build_review_manifest(pages, {"sha256": "old"}, target=1)
    previous["candidates"][0]["page_references"][0]["pdf_sha256"] = "0" * 64

    with pytest.raises(ValueError, match="does not resolve in current local snapshot"):
        build_review_manifest(
            pages,
            {"sha256": "current"},
            target=1,
            previous_manifest=previous,
        )


def test_cli_refresh_loads_existing_review_before_overwriting(tmp_path, monkeypatch) -> None:
    import scripts.prepare_g1_review as review

    pages = [
        _page(2026, "001", 1, ("contract_extract",)),
        _page(2013, "002", 1, ("administrative_act",)),
    ]
    output = tmp_path / "review.json"
    previous = build_review_manifest(pages[:1], {"sha256": "old"}, target=1)
    previous["candidates"][0]["human_labels"]["status"] = "human_reviewed"
    previous["candidates"][0]["human_labels"]["publication_type"] = {
        "value": "contract_extract",
        "status": "human_reviewed",
    }
    output.write_text(json.dumps(previous), encoding="utf-8")
    monkeypatch.setattr(
        review,
        "scan_local_pdfs",
        lambda root: (pages, {"sha256": "current", "pdf_count": 2}),
    )

    assert review.main(["--root", str(tmp_path), "--output", str(output), "--target", "2"]) == 0
    refreshed = json.loads(output.read_text(encoding="utf-8"))

    assert refreshed["candidate_count"] == 2
    assert refreshed["reviewed_edition_count"] == 1
    assert refreshed["candidates"][0]["human_labels"] == previous["candidates"][0]["human_labels"]
    assert refreshed["candidates"][1]["human_labels"]["status"] == "pending_human"


def test_local_scan_hashes_only_paths_inside_snapshot_root(tmp_path, monkeypatch) -> None:
    import scripts.prepare_g1_review as review

    class FakeEngine:
        page_count = 1

        def __init__(self, content, **kwargs):
            self.content = content

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            return None

        def page_text(self, page_index):
            return "PUBLICAÇÃO DO CONTRATO"

    monkeypatch.setattr(review, "Pypdfium2Engine", FakeEngine)
    root = tmp_path / "study"
    pdf_dir = root / "alepi" / "2026" / "n-001-20260102-main"
    pdf_dir.mkdir(parents=True)
    pdf_path = pdf_dir / "sample.pdf"
    content = b"local synthetic pdf bytes"
    pdf_path.write_bytes(content)
    outside_pdf = tmp_path / "outside.pdf"
    outside_pdf.write_bytes(b"must not be read")
    (root / "linked-outside.pdf").symlink_to(outside_pdf)

    pages, summary = scan_local_pdfs(root)

    assert summary["pdf_count"] == 2
    assert summary["verified_local_path_count"] == 1
    assert summary["verified_sha256_count"] == 1
    assert summary["rejected_path_count"] == 1
    assert summary["failed_pdf_count"] == 1
    assert pages[0].pdf_sha256 == hashlib.sha256(content).hexdigest()
    assert pages[0].edition_id == "alepi:2026:001:2026-01-02:0"
    assert pages[0].page_number == 1
