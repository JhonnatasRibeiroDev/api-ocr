from __future__ import annotations

import pytest

from scripts.propose_g1_census_complement import build_proposal


def _row(number: str, day: str, portal_hash: str, *, files: bool = True):
    return {
        "numero": number,
        "data": day,
        "arquivos": [{"nome": f"DO-{number}.pdf", "hash": portal_hash}] if files else [],
    }


def _proposal(editions, selected=None, limit=30):
    return build_proposal(
        editions,
        selected or [],
        census_sha256="a" * 64,
        historical_snapshot_date="2026-12-15",
        seed=20261215,
        limit=limit,
    )


def test_proposal_excludes_selected_and_is_stable_and_year_balanced():
    editions = [
        _row("001", "02/01/2013", "a" * 32),
        _row("002", "03/01/2013", "b" * 32),
        _row("001", "02/01/2014", "c" * 32),
        _row("002", "03/01/2014", "d" * 32),
    ]
    selected = ["alepi:2013:001:2013-01-02:0"]

    first = _proposal(editions, selected, limit=3)
    second = _proposal(editions, selected, limit=3)

    ids = [candidate["issue_id"] for candidate in first["candidates"]]
    assert first == second
    assert selected[0] not in ids
    assert len(ids) == len(set(ids)) == 3
    assert [item["year"] for item in first["candidates"][:2]] == [2013, 2014]
    assert all(
        item["confirmation_status"] == "requires_current_session_confirmation"
        for item in first["candidates"]
    )
    assert all(item["page_count"] == "unavailable" for item in first["candidates"])


def test_duplicate_edition_identity_is_withheld_without_guessing_dup_seq():
    duplicate = _row("191", "02/10/2024", "a" * 32)
    proposal = _proposal([duplicate, duplicate])

    assert proposal["candidates"] == []
    assert proposal["ambiguous_duplicate_rows_withheld"] == 2
    assert proposal["shortfall_to_limit"] == 30


def test_number_zero_padding_does_not_bypass_selected_identity_exclusion():
    proposal = _proposal(
        [_row("001", "02/01/2013", "a" * 32)],
        ["alepi:2013:1:2013-01-02:0"],
    )

    assert proposal["candidates"] == []


def test_shared_portal_hash_across_distinct_editions_is_withheld():
    proposal = _proposal(
        [
            _row("191", "02/10/2024", "a" * 32),
            _row("192", "03/10/2024", "a" * 32),
        ]
    )

    assert proposal["candidates"] == []
    assert proposal["ambiguous_shared_portal_hash_rows_withheld"] == 2


def test_no_hash_rows_are_not_candidates_and_gaps_are_explicit():
    proposal = _proposal([_row("193", "04/10/2024", "", files=False)])

    assert proposal["candidates"] == []
    assert proposal["rows_without_portal_hash_withheld"] == 1
    assert proposal["gaps"]["largest_smallest"] == "unavailable without complete page counts"
    assert (
        proposal["gaps"]["intentional_type_labels"] == "unavailable without human-confirmed labels"
    )


def test_invalid_date_hash_and_duplicate_manifest_ids_are_rejected():
    with pytest.raises(ValueError, match="data inválida"):
        _proposal([_row("001", "2024-01-02", "a" * 32)])
    with pytest.raises(ValueError, match="hash de portal inválido"):
        _proposal([_row("001", "02/01/2024", "not-a-hash")])
    with pytest.raises(ValueError, match="issue_id selecionado repetido"):
        _proposal([], ["alepi:2024:001:2024-01-02:0"] * 2)
