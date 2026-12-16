from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

import scripts.record_g1_review as review


class FakePdfEngine:
    page_count = 2

    def __init__(self, content: bytes):
        self.content = content

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return None


def _fixture(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(review, "Pypdfium2Engine", FakePdfEngine)
    root = tmp_path / "blobs"
    pdf_dir = root / "alepi" / "2026" / "n-001-20260102-main"
    pdf_dir.mkdir(parents=True)
    pdf_path = pdf_dir / "sample.pdf"
    content = b"synthetic local pdf bytes"
    pdf_path.write_bytes(content)
    sha256 = hashlib.sha256(content).hexdigest()
    manifest_path = tmp_path / "queue.json"
    manifest = {
        "review_status": "pending_human",
        "reviewed_edition_count": 0,
        "g1_labeled_edition_target": 30,
        "g1_labeled_edition_shortfall": 30,
        "candidates": [
            {
                "candidate_id": "g1-edition-0001",
                "edition_id": "alepi:2026:001:2026-01-02:0",
                "page_references": [{"pdf_sha256": sha256, "page_reference": 2}],
                "human_labels": {
                    "status": "pending_human",
                    "publication_type": {"value": None, "status": "pending_human"},
                    "page_start": {"value": None, "status": "pending_human"},
                    "page_end": {"value": None, "status": "pending_human"},
                    "fields": {"amount": {"value": None, "status": "pending_human"}},
                },
            }
        ],
    }
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    taxonomy_path = tmp_path / "07-taxonomy.md"
    taxonomy_path.write_text(
        "## 5. Catálogo de tipos\n| `contract_extract` | Extrato |\n"
        "| `contract_amendment` | Aditivo |\n## 6. Fichas\n",
        encoding="utf-8",
    )
    return manifest_path, root, taxonomy_path, sha256, pdf_path


def _record(
    manifest_path,
    root,
    taxonomy_path,
    sha256,
    *,
    label="contract_extract",
    page=2,
    reviewer="reviewer-1",
    timestamp="2026-12-15T12:30:00-03:00",
):
    return review.record_human_confirmation(
        manifest_path,
        root,
        taxonomy_path,
        edition_id="alepi:2026:001:2026-01-02:0",
        pdf_sha256=sha256,
        page_number=page,
        publication_type=label,
        reviewer=reviewer,
        reviewed_at=timestamp,
    )


def test_human_confirmation_records_label_evidence_and_preserves_other_fields(
    tmp_path, monkeypatch
) -> None:
    manifest_path, root, taxonomy_path, sha256, _ = _fixture(tmp_path, monkeypatch)

    updated = _record(manifest_path, root, taxonomy_path, sha256)
    candidate = updated["candidates"][0]

    assert candidate["human_labels"]["status"] == "human_labeled"
    assert candidate["human_labels"]["publication_type"] == {
        "value": "contract_extract",
        "status": "human_confirmed",
        "reviewer": "reviewer-1",
        "reviewed_at": "2026-12-15T15:30:00Z",
        "evidence": {"pdf_sha256": sha256, "page_reference": 2},
    }
    assert candidate["human_labels"]["page_start"] == {
        "value": None,
        "status": "pending_human",
    }
    assert candidate["human_labels"]["fields"]["amount"]["status"] == "pending_human"
    assert candidate["human_reviews"] == [
        {
            "field": "publication_type",
            "value": "contract_extract",
            "status": "human_confirmation_recorded",
            "reviewer": "reviewer-1",
            "reviewed_at": "2026-12-15T15:30:00Z",
            "evidence": {"pdf_sha256": sha256, "page_reference": 2},
        }
    ]
    assert updated["reviewed_edition_count"] == 1
    assert updated["g1_labeled_edition_shortfall"] == 29
    assert updated["review_status"] == "pending_human"
    assert "text" not in json.dumps(updated)


def test_stale_hash_is_rejected_without_changing_queue(tmp_path, monkeypatch) -> None:
    manifest_path, root, taxonomy_path, sha256, pdf_path = _fixture(tmp_path, monkeypatch)
    before = manifest_path.read_bytes()
    pdf_path.write_bytes(b"replacement bytes create a stale hash")

    with pytest.raises(ValueError, match="does not resolve"):
        _record(manifest_path, root, taxonomy_path, sha256)

    assert manifest_path.read_bytes() == before


@pytest.mark.parametrize("page", [1, 3])
def test_unreferenced_or_out_of_range_page_is_rejected(tmp_path, monkeypatch, page) -> None:
    manifest_path, root, taxonomy_path, sha256, _ = _fixture(tmp_path, monkeypatch)
    before = manifest_path.read_bytes()

    with pytest.raises(ValueError, match="page"):
        _record(manifest_path, root, taxonomy_path, sha256, page=page)

    assert manifest_path.read_bytes() == before


def test_conflicting_confirmation_preserves_both_reviews_and_stays_pending(
    tmp_path, monkeypatch
) -> None:
    manifest_path, root, taxonomy_path, sha256, _ = _fixture(tmp_path, monkeypatch)
    _record(manifest_path, root, taxonomy_path, sha256)

    conflict = _record(
        manifest_path,
        root,
        taxonomy_path,
        sha256,
        label="contract_amendment",
        reviewer="reviewer-2",
        timestamp="2026-12-16T10:00:00Z",
    )
    candidate = conflict["candidates"][0]

    assert [event["value"] for event in candidate["human_reviews"]] == [
        "contract_extract",
        "contract_amendment",
    ]
    assert candidate["human_labels"]["publication_type"] == {
        "value": None,
        "status": "conflict_pending_human",
    }
    assert candidate["human_labels"]["status"] == "pending_human"
    assert conflict["reviewed_edition_count"] == 0
    assert conflict["review_status"] == "pending_human"


def test_reviewer_cpf_and_unknown_taxonomy_code_are_rejected(tmp_path, monkeypatch) -> None:
    manifest_path, root, taxonomy_path, sha256, _ = _fixture(tmp_path, monkeypatch)
    before = manifest_path.read_bytes()

    with pytest.raises(ValueError, match="reviewer"):
        _record(manifest_path, root, taxonomy_path, sha256, reviewer="12345678909")
    with pytest.raises(ValueError, match="taxonomy"):
        _record(manifest_path, root, taxonomy_path, sha256, label="invented_type")

    assert manifest_path.read_bytes() == before
