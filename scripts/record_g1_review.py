"""Record one explicit human publication-type confirmation in the local G1 queue.

The command stores only a taxonomy code, reviewer identifier, UTC timestamp, and
PDF hash/page evidence. It never stores extracted text, CPF, or private-person
names, and it does not approve the G1 gate.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.modules.extract.parsing import Pypdfium2Engine
from scripts.prepare_g1_review import _edition_metadata

DEFAULT_MANIFEST = Path("docs/research/g1-candidatos-revisao.json")
DEFAULT_ROOT = Path("data/study-g1/blobs")
DEFAULT_TAXONOMY = Path("docs/07-extratores-e-taxonomia.md")
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
REVIEWER_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.@-]{0,79}$")
CPF_PATTERN = re.compile(r"(?<!\d)\d{3}\.?\d{3}\.?\d{3}-?\d{2}(?!\d)")
MASKED_CPF_PATTERN = re.compile(r"(?<!\d)\d{3}\.\d{3}\.\*{3}-\*{2}(?!\d)")


def _taxonomy_codes(path: Path) -> set[str]:
    text = path.read_text(encoding="utf-8")
    try:
        catalog = text.split("## 5. Catálogo de tipos", 1)[1].split("## 6. Fichas", 1)[0]
    except IndexError as exc:
        raise ValueError("Taxonomy catalog section is missing") from exc
    return set(re.findall(r"^\|\s*`([a-z][a-z0-9_]*)`\s*\|", catalog, re.MULTILINE))


def _parse_timestamp(value: str | None) -> str:
    if value is None:
        parsed = datetime.now(timezone.utc)
    else:
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("reviewed_at must be an ISO-8601 timestamp") from exc
        if parsed.tzinfo is None:
            raise ValueError("reviewed_at must include a timezone")
        parsed = parsed.astimezone(timezone.utc)
    return parsed.isoformat(timespec="seconds").replace("+00:00", "Z")


def _validate_local_reference(
    root: Path,
    edition_id: str,
    pdf_sha256: str,
    page_number: int,
) -> None:
    root = root.resolve(strict=True)
    for path in sorted(root.rglob("*.pdf")):
        if not path.is_file():
            continue
        resolved = path.resolve()
        if not resolved.is_relative_to(root):
            continue
        relative_path = resolved.relative_to(root)
        _, local_edition_id, _, _, _ = _edition_metadata(relative_path)
        if local_edition_id != edition_id:
            continue
        content = resolved.read_bytes()
        if hashlib.sha256(content).hexdigest() != pdf_sha256:
            continue
        try:
            with Pypdfium2Engine(content) as engine:
                page_count = engine.page_count
        except Exception as exc:
            raise ValueError("Referenced local PDF cannot be parsed") from exc
        if page_number > page_count:
            raise ValueError("Referenced page is outside the current local PDF")
        return
    raise ValueError("Edition/hash does not resolve to a PDF path in the current local snapshot")


def _atomic_write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    contents = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", delete=False
        ) as temporary:
            temporary_path = Path(temporary.name)
            temporary.write(contents)
            temporary.flush()
            os.fsync(temporary.fileno())
        os.replace(temporary_path, path)
        directory_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def record_human_confirmation(
    manifest_path: Path,
    root: Path,
    taxonomy_path: Path,
    *,
    edition_id: str,
    pdf_sha256: str,
    page_number: int,
    publication_type: str,
    reviewer: str,
    reviewed_at: str | None = None,
) -> dict[str, Any]:
    if not SHA256_PATTERN.fullmatch(pdf_sha256):
        raise ValueError("pdf_sha256 must be 64 lowercase hexadecimal characters")
    if page_number < 1:
        raise ValueError("page must be positive")
    if (
        not REVIEWER_PATTERN.fullmatch(reviewer)
        or CPF_PATTERN.search(reviewer)
        or MASKED_CPF_PATTERN.search(reviewer)
    ):
        raise ValueError("reviewer must be a short identifier without CPF or free text")

    taxonomy = _taxonomy_codes(taxonomy_path)
    if publication_type not in taxonomy:
        raise ValueError("publication_type must be a code in the current docs/07 taxonomy")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or not isinstance(manifest.get("candidates"), list):
        raise ValueError("Review manifest has invalid structure")
    candidates = [
        candidate
        for candidate in manifest["candidates"]
        if isinstance(candidate, dict) and candidate.get("edition_id") == edition_id
    ]
    if len(candidates) != 1:
        raise ValueError("Edition must resolve to exactly one candidate in the current queue")
    candidate = candidates[0]
    references = candidate.get("page_references")
    if not isinstance(references, list) or not any(
        reference.get("pdf_sha256") == pdf_sha256 and reference.get("page_reference") == page_number
        for reference in references
        if isinstance(reference, dict)
    ):
        raise ValueError("Hash/page pair is not a reference for this edition in the queue")

    _validate_local_reference(root, edition_id, pdf_sha256, page_number)
    timestamp = _parse_timestamp(reviewed_at)

    human_labels = candidate.get("human_labels")
    if not isinstance(human_labels, dict):
        raise ValueError("Candidate has invalid human_labels")
    type_label = human_labels.get("publication_type")
    if not isinstance(type_label, dict):
        raise ValueError("Candidate has invalid publication_type label")
    reviews = candidate.setdefault("human_reviews", [])
    if not isinstance(reviews, list):
        raise ValueError("Candidate has invalid human_reviews history")

    review = {
        "field": "publication_type",
        "value": publication_type,
        "status": "human_confirmation_recorded",
        "reviewer": reviewer,
        "reviewed_at": timestamp,
        "evidence": {"pdf_sha256": pdf_sha256, "page_reference": page_number},
    }
    if review in reviews:
        raise ValueError("This confirmation is already present in the review history")

    prior_value = type_label.get("value")
    prior_status = type_label.get("status")
    reviews.append(review)
    if prior_status == "pending_human" and prior_value is None:
        human_labels["publication_type"] = {
            "value": publication_type,
            "status": "human_confirmed",
            "reviewer": reviewer,
            "reviewed_at": timestamp,
            "evidence": {"pdf_sha256": pdf_sha256, "page_reference": page_number},
        }
        human_labels["status"] = "human_labeled"
    elif prior_value == publication_type and prior_status in {"human_confirmed", "human_labeled"}:
        pass
    else:
        human_labels["publication_type"] = {
            "value": None,
            "status": "conflict_pending_human",
        }
        human_labels["status"] = "pending_human"

    manifest["reviewed_edition_count"] = sum(
        item.get("human_labels", {}).get("status") in {"human_labeled", "human_reviewed"}
        for item in manifest["candidates"]
        if isinstance(item, dict)
    )
    labeled_target = manifest.get("g1_labeled_edition_target", 30)
    manifest["g1_labeled_edition_shortfall"] = max(
        0, int(labeled_target) - manifest["reviewed_edition_count"]
    )
    # Recording one label never changes the queue or G1 gate to an approved state.
    manifest["review_status"] = "pending_human"
    _atomic_write_json(manifest_path, manifest)
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--taxonomy", type=Path, default=DEFAULT_TAXONOMY)
    parser.add_argument("--edition-id", required=True)
    parser.add_argument("--pdf-sha256", required=True)
    parser.add_argument("--page", type=int, required=True)
    parser.add_argument("--publication-type", required=True)
    parser.add_argument("--reviewer", required=True)
    parser.add_argument(
        "--reviewed-at", help="ISO-8601 timestamp with timezone; default is current UTC"
    )
    args = parser.parse_args(argv)
    try:
        manifest = record_human_confirmation(
            args.manifest,
            args.root,
            args.taxonomy,
            edition_id=args.edition_id,
            pdf_sha256=args.pdf_sha256,
            page_number=args.page,
            publication_type=args.publication_type,
            reviewer=args.reviewer,
            reviewed_at=args.reviewed_at,
        )
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"Confirmação não registrada: {type(exc).__name__}", file=sys.stderr)
        return 2
    print(
        "Confirmação humana registrada para uma edição; fila permanece pendente; "
        f"edições rotuladas: {manifest['reviewed_edition_count']}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
