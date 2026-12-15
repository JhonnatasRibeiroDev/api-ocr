"""Testes offline da substituição proposta (função pura; sem rede, sem disco)."""

import copy

import pytest

from substituicao import ListingMismatch, draw_key, is_lost, plan_replacements

LISTING_SHA = "L" * 64


def issue(issue_id, date, files, *, status="partial"):
    return {
        "issue_id": issue_id,
        "storage_issue_key": "k-" + issue_id,
        "number": issue_id.split(":")[2],
        "publication_date": date,
        "year": int(date[:4]),
        "dup_seq": 0,
        "selection_reason": "random_stratified_year_month_size_tertile",
        "status": status,
        "files": files,
    }


def failed(hash_char):
    return {"original_filename": "x.pdf", "portal_hash": hash_char * 32, "status": "failed_final"}


def stored(hash_char):
    return {
        "original_filename": "y.pdf",
        "portal_hash": hash_char * 32,
        "status": "stored",
        "sha256": "s",
    }


def row(issue_id, date, hash_char):
    return {
        "issue_id": issue_id,
        "storage_issue_key": "k-" + issue_id,
        "number": issue_id.split(":")[2],
        "publication_date": date,
        "year": int(date[:4]),
        "dup_seq": 0,
        "files": [{"name": "c.pdf", "portal_hash": hash_char * 32}],
    }


def manifest():
    lost_a = issue("alepi:2013:077:2013-04-24:0", "2013-04-24", [failed("a")])
    lost_b = issue("alepi:2014:022:2014-01-31:0", "2014-01-31", [failed("b")])
    ok_c = issue("alepi:2015:013:2015-01-20:0", "2015-01-20", [stored("c")], status="stored")
    return {
        "seed": 7,
        "source_listing": {"source_listing_sha256": LISTING_SHA},
        "selection_issue_ids": [lost_a["issue_id"], lost_b["issue_id"], ok_c["issue_id"]],
        "issues": [lost_a, lost_b, ok_c],
        "failures": [
            {"stage": "download", "error_type": "PortalHTTPError", "issue_id": lost_a["issue_id"]}
        ],
    }


LISTING = [
    row("alepi:2013:080:2013-04-30:0", "2013-04-30", "1"),
    row("alepi:2013:081:2013-04-02:0", "2013-04-02", "2"),
    row("alepi:2013:090:2013-05-10:0", "2013-05-10", "3"),  # mês errado: nunca escolhido
    row("alepi:2015:013:2015-01-20:0", "2015-01-20", "4"),  # já selecionado: excluído
    # Nenhum candidato livre em 2014-01 (só existe a própria edição perdida, excluída por ser selecionada).
]


def test_lost_edition_detection_requires_no_stored_and_all_terminal():
    iid = "alepi:2013:001:2013-01-01:0"
    assert is_lost(issue(iid, "2013-01-01", [failed("a")]))
    assert not is_lost(issue(iid, "2013-01-01", [failed("a"), stored("b")]))
    # 'failed' (genérico) não é perda final: continua retentável.
    assert not is_lost(issue(iid, "2013-01-01", [{"status": "failed", "portal_hash": "a" * 32}]))


def test_replacement_is_same_year_month_unselected_and_linked_both_ways():
    result = plan_replacements(manifest(), LISTING, seed=7, listing_sha256=LISTING_SHA)
    by_lost = {
        r["lost"]: r["replacement"] for r in result["manifest"]["replacement_plan"]["replacements"]
    }
    replacement_id = by_lost["alepi:2013:077:2013-04-24:0"]
    assert replacement_id in {"alepi:2013:080:2013-04-30:0", "alepi:2013:081:2013-04-02:0"}
    new = next(i for i in result["new_issues"] if i["issue_id"] == replacement_id)
    assert new["replacement_for"] == "alepi:2013:077:2013-04-24:0"
    assert new["selection_reason"] == "replacement_same_year_month"
    assert new["publication_date"].startswith("2013-04")
    assert replacement_id not in manifest()["selection_issue_ids"]


def test_original_lost_edition_and_failures_are_preserved():
    original = manifest()
    result = plan_replacements(original, LISTING, seed=7, listing_sha256=LISTING_SHA)
    out = result["manifest"]
    lost = next(i for i in out["issues"] if i["issue_id"] == "alepi:2013:077:2013-04-24:0")
    before = next(i for i in original["issues"] if i["issue_id"] == "alepi:2013:077:2013-04-24:0")
    assert lost["files"] == before["files"]
    assert lost["status"] == before["status"]
    assert lost["superseded_by"] in {"alepi:2013:080:2013-04-30:0", "alepi:2013:081:2013-04-02:0"}
    assert out["failures"] == original["failures"]
    assert out["selection_issue_ids"] == original["selection_issue_ids"]


def test_selection_is_deterministic_for_same_seed_and_listing():
    first = plan_replacements(manifest(), LISTING, seed=7, listing_sha256=LISTING_SHA)
    second = plan_replacements(manifest(), LISTING, seed=7, listing_sha256=LISTING_SHA)
    assert first["manifest"]["replacement_plan"] == second["manifest"]["replacement_plan"]


def test_choice_is_minimum_draw_key_within_stratum():
    result = plan_replacements(manifest(), LISTING, seed=7, listing_sha256=LISTING_SHA)
    chosen = result["manifest"]["replacement_plan"]["replacements"][0]["replacement"]
    candidates = ["alepi:2013:080:2013-04-30:0", "alepi:2013:081:2013-04-02:0"]
    assert chosen == min(candidates, key=lambda c: draw_key(7, c))


def test_empty_stratum_is_an_explicit_gap_not_a_cross_month_draw():
    data = manifest()
    data["issues"][1]["publication_date"] = "2014-01-31"
    result = plan_replacements(
        data,
        [r for r in LISTING if r["publication_date"][:4] != "2013"],
        seed=7,
        listing_sha256=LISTING_SHA,
    )
    gap_ids = {g["issue_id"] for g in result["gaps"]}
    assert gap_ids == {"alepi:2013:077:2013-04-24:0", "alepi:2014:022:2014-01-31:0"}
    assert result["new_issues"] == []
    assert result["manifest"]["replacement_plan"]["gaps"] == result["gaps"]


def test_listing_hash_mismatch_plans_nothing():
    with pytest.raises(ListingMismatch):
        plan_replacements(manifest(), LISTING, seed=7, listing_sha256="M" * 64)


def test_input_manifest_is_not_mutated():
    original = manifest()
    snapshot = copy.deepcopy(original)
    plan_replacements(original, LISTING, seed=7, listing_sha256=LISTING_SHA)
    assert original == snapshot


def test_replanning_is_idempotent():
    first = plan_replacements(manifest(), LISTING, seed=7, listing_sha256=LISTING_SHA)
    second = plan_replacements(first["manifest"], LISTING, seed=7, listing_sha256=LISTING_SHA)
    assert second["new_issues"] == []
    assert len(second["manifest"]["issues"]) == len(first["manifest"]["issues"])
