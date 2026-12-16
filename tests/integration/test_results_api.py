"""Resultados pela API: extração REAL (PDFium) de um PDF REAL, gravada no Postgres e lida por HTTP.

O job roda em processo, com o mesmo código do worker (`run_job`), para que cada teste seja rápido
e determinístico; o caminho completo pelo Celery está em `test_e2e_worker.py`.
"""

import io
import json
import uuid
from typing import Any

import pytest
from pypdf import PdfReader, PdfWriter
from sqlalchemy import func, select

from app.domain.jobs import JobStatus
from app.domain.results import SCHEMA_VERSION
from app.domain.users import UserRole
from app.models import Job, PageRecord
from app.repositories import jobs as jobs_repo
from app.schemas.results import DocumentResult
from app.services.processing import run_job
from app.storage.local import LocalStorage
from tests.factories import REAL_PDF, make_pdf
from tests.integration.conftest import Api
from tests.pdfs import text_pdf

DOCS = "/api/v1/documents"


def process(api: Api, doc_id: str) -> dict[str, object]:
    """Roda o job pendente do documento com o pipeline real, em processo."""
    with api.sessions() as session:
        job = jobs_repo.latest_for_document(session, uuid.UUID(doc_id))
        assert job is not None
        job_id = job.id
    return run_job(api.sessions, LocalStorage(api.storage_root), api.settings, job_id)


def upload_and_process(api: Api, headers: dict[str, str], content: bytes, **form: Any) -> str:
    response = api.upload(headers, content, **form)
    assert response.status_code == 202, response.text
    doc_id: str = response.json()["document"]["id"]
    assert process(api, doc_id) == {"status": "completed"}
    return doc_id


@pytest.fixture
def mixed(api: Api) -> tuple[Api, dict[str, str], str]:
    headers = api.headers_for("ana@example.com")
    return (
        api,
        headers,
        upload_and_process(
            api, headers, REAL_PDF.read_bytes(), filename="t.pdf", engine="rapidocr", language="fra"
        ),
    )


# --------------------------------------------------------------------------- documento misto
class TestMixedDocument:
    def test_pages_lists_the_classification_of_each_page(
        self, mixed: tuple[Api, dict[str, str], str]
    ) -> None:
        api, headers, doc_id = mixed
        response = api.client.get(f"{DOCS}/{doc_id}/pages", headers=headers)
        assert response.status_code == 200, response.text
        body = response.json()

        assert body["document_id"] == doc_id
        assert body["schema_version"] == SCHEMA_VERSION
        assert body["page_count"] == 3
        items = body["items"]
        assert [(i["page"], i["classification"], i["status"]) for i in items] == [
            (1, "digital", "extracted"),
            (2, "scanned", "needs_ocr"),
            (3, "scanned", "needs_ocr"),
        ]
        assert items[0]["block_count"] > 50
        assert items[0]["ocr_region_count"] == 0
        assert items[1]["ocr_region_count"] == 2
        assert (items[0]["width"], items[0]["height"], items[0]["unit"]) == (595.28, 841.89, "pt")
        assert items[0]["engines"][0]["name"] == "pypdfium2"

        summary = body["summary"]
        assert summary["pages_selected"] == 3
        assert summary["pages_by_status"] == {"extracted": 1, "needs_ocr": 2}
        assert summary["pages_needing_ocr"] == [2, 3]
        assert summary["pages_failed"] == []
        assert summary["complete"] is False  # o conteúdo das páginas 2 e 3 está nas imagens

    def test_a_single_page_carries_text_blocks_with_coordinates_and_signals(
        self, mixed: tuple[Api, dict[str, str], str]
    ) -> None:
        api, headers, doc_id = mixed
        response = api.client.get(f"{DOCS}/{doc_id}/pages/1", headers=headers)
        assert response.status_code == 200, response.text
        page = response.json()

        assert page["page"] == 1
        assert page["classification"] == "digital"
        first = page["blocks"][0]
        assert first["text"] == "Presidente: Dep. Themistocles Filho"
        assert first["source"] == "native"
        assert first["confidence"] is None
        x0, y0, x1, y1 = first["bbox"]
        assert 0 <= x0 < x1 <= page["width"]
        assert 0 <= y0 < y1 <= page["height"]
        assert [w["text"] for w in first["words"]] == [
            "Presidente:",
            "Dep.",
            "Themistocles",
            "Filho",
        ]
        assert page["signals"]["native_chars"] > 2000
        assert page["text"].splitlines()[0] == first["text"]

    def test_a_scanned_page_exposes_where_ocr_is_needed(
        self, mixed: tuple[Api, dict[str, str], str]
    ) -> None:
        api, headers, doc_id = mixed
        page = api.client.get(f"{DOCS}/{doc_id}/pages/2", headers=headers).json()
        assert page["status"] == "needs_ocr"
        assert len(page["ocr_regions"]) == 2
        assert {w["code"] for w in page["warnings"]} == {
            "partial_native_text",
            "ocr_failed",
        }
        assert 0 < len(page["blocks"]) < 10  # só o cabeçalho nativo

    def test_text_is_plain_with_form_feed_between_pages_and_flags_the_incomplete_ones(
        self, mixed: tuple[Api, dict[str, str], str]
    ) -> None:
        api, headers, doc_id = mixed
        response = api.client.get(f"{DOCS}/{doc_id}/text", headers=headers)
        assert response.status_code == 200, response.text
        assert response.headers["content-type"] == "text/plain; charset=utf-8"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["cache-control"] == "private, no-store"
        # O texto das páginas 2 e 3 está incompleto, e quem lê só o corpo precisa saber disso.
        assert response.headers["x-result-complete"] == "false"
        assert response.headers["x-pages-needing-ocr"] == "2,3"

        pages = response.text.split("\f")
        assert len(pages) == 3
        assert pages[0].startswith("Presidente: Dep. Themistocles Filho\n")
        assert all(page.endswith("\n") for page in pages)

    def test_json_is_the_complete_canonical_result(
        self, mixed: tuple[Api, dict[str, str], str]
    ) -> None:
        api, headers, doc_id = mixed
        response = api.client.get(f"{DOCS}/{doc_id}/json", headers=headers)
        assert response.status_code == 200, response.text
        assert response.headers["content-type"] == "application/json"
        assert response.headers["x-content-type-options"] == "nosniff"

        document = DocumentResult.model_validate_json(response.content)
        assert document.document_id == uuid.UUID(doc_id)
        assert document.filename == "t.pdf"
        assert (document.kind, document.page_count) == ("pdf", 3)
        assert [p.page for p in document.pages] == [1, 2, 3]
        assert document.summary.pages_needing_ocr == [2, 3]
        assert [e.name for e in document.engines] == ["pypdfium2"]
        assert document.pages[0].blocks[0].words  # palavras por padrão

    def test_json_without_words_is_smaller_and_otherwise_identical(
        self, mixed: tuple[Api, dict[str, str], str]
    ) -> None:
        api, headers, doc_id = mixed
        full = api.client.get(f"{DOCS}/{doc_id}/json", headers=headers)
        slim = api.client.get(f"{DOCS}/{doc_id}/json?include_words=false", headers=headers)
        assert slim.status_code == 200
        assert len(slim.content) < len(full.content) * 0.7
        for page in slim.json()["pages"]:
            assert all("words" not in block for block in page["blocks"])
        assert slim.json()["summary"] == full.json()["summary"]

    def test_the_job_records_what_the_extraction_did(
        self, mixed: tuple[Api, dict[str, str], str]
    ) -> None:
        api, headers, doc_id = mixed
        status = api.client.get(f"{DOCS}/{doc_id}/status", headers=headers).json()
        assert status["status"] == "completed"
        stages = status["job"]["details"]["stages"]
        assert [s["name"] for s in stages] == ["integrity_check", "native_extraction"]
        extraction = stages[1]
        assert extraction["pages_selected"] == 3
        assert extraction["pages_needing_ocr"] == [2, 3]
        assert extraction["pages_failed"] == []
        assert extraction["engine"]["name"] == "pypdfium2"
        assert "progress" not in status["job"]["details"]  # o andamento some ao concluir

    def test_processing_leaves_nothing_behind_in_storage(
        self, mixed: tuple[Api, dict[str, str], str]
    ) -> None:
        api, _, doc_id = mixed
        assert api.stored_files() == {f"documents/{doc_id}/original"}
        assert list((api.storage_root / ".incoming").iterdir()) == []


# ------------------------------------------------------------------------- documento digital
def test_a_fully_digital_document_is_complete(api: Api) -> None:
    headers = api.headers_for("ana@example.com")
    doc_id = upload_and_process(api, headers, text_pdf("Contrato de teste"))

    text = api.client.get(f"{DOCS}/{doc_id}/text", headers=headers)
    assert text.text == "Contrato de teste\n"
    assert text.headers["x-result-complete"] == "true"
    assert "x-pages-needing-ocr" not in text.headers
    summary = api.client.get(f"{DOCS}/{doc_id}/pages", headers=headers).json()["summary"]
    assert summary["complete"] is True


def test_a_blank_document_completes_with_empty_pages(api: Api) -> None:
    headers = api.headers_for("ana@example.com")
    doc_id = upload_and_process(api, headers, make_pdf(pages=2, marker="blank"))
    items = api.client.get(f"{DOCS}/{doc_id}/pages", headers=headers).json()["items"]
    assert [(i["classification"], i["status"]) for i in items] == [("empty", "empty")] * 2
    assert api.client.get(f"{DOCS}/{doc_id}/text", headers=headers).text == "\f"


def test_a_long_document_streams_across_database_batches_in_order(api: Api) -> None:
    reader = PdfReader(REAL_PDF)
    writer = PdfWriter()
    for _ in range(45):  # mais que dois lotes de leitura (20 páginas)
        writer.add_page(reader.pages[0])
    buffer = io.BytesIO()
    writer.write(buffer)
    headers = api.headers_for("ana@example.com")
    doc_id = upload_and_process(api, headers, buffer.getvalue())

    document = api.client.get(f"{DOCS}/{doc_id}/json", headers=headers).json()
    assert [p["page"] for p in document["pages"]] == list(range(1, 46))
    text = api.client.get(f"{DOCS}/{doc_id}/text", headers=headers).text
    assert text.count("\f") == 44
    assert all(page.startswith("Presidente:") for page in text.split("\f"))


def test_page_selection_limits_what_is_extracted_and_readable(api: Api) -> None:
    headers = api.headers_for("ana@example.com")
    doc_id = upload_and_process(api, headers, REAL_PDF.read_bytes(), pages="1,3")

    items = api.client.get(f"{DOCS}/{doc_id}/pages", headers=headers).json()["items"]
    assert [i["page"] for i in items] == [1, 3]
    assert api.client.get(f"{DOCS}/{doc_id}/text", headers=headers).text.count("\f") == 1

    skipped = api.client.get(f"{DOCS}/{doc_id}/pages/2", headers=headers)
    assert skipped.status_code == 404
    assert skipped.json()["code"] == "page_not_processed"
    assert api.client.get(f"{DOCS}/{doc_id}/pages/3", headers=headers).status_code == 200


# --------------------------------------------------------------------- estados sem resultado
class TestWhenThereIsNoResult:
    ENDPOINTS = ("pages", "pages/1", "text", "json")

    def test_queued_job_is_409_result_not_ready_on_every_endpoint(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        doc_id = api.upload(headers, make_pdf(marker="queued")).json()["document"]["id"]
        for endpoint in self.ENDPOINTS:
            response = api.client.get(f"{DOCS}/{doc_id}/{endpoint}", headers=headers)
            assert response.status_code == 409, endpoint
            assert response.json()["code"] == "result_not_ready", endpoint

    def test_running_job_is_also_not_ready(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        doc_id = api.upload(headers, make_pdf(marker="running")).json()["document"]["id"]
        with api.sessions() as session:
            job = jobs_repo.latest_for_document(session, uuid.UUID(doc_id))
            assert job is not None
            jobs_repo.start(session, job.id, redelivered=False)
            session.commit()
        response = api.client.get(f"{DOCS}/{doc_id}/text", headers=headers)
        assert (response.status_code, response.json()["code"]) == (409, "result_not_ready")

    def test_failed_job_says_why(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        doc_id = api.upload(headers, make_pdf(marker="tampered")).json()["document"]["id"]
        (api.storage_root / "documents" / doc_id / "original").unlink()
        assert process(api, doc_id) == {"status": "failed"}

        response = api.client.get(f"{DOCS}/{doc_id}/json", headers=headers)
        assert response.status_code == 409
        assert response.json()["code"] == "processing_failed"
        assert "original não foi encontrado" in response.json()["detail"]

    def test_cancelled_job_has_no_result(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        doc_id = api.upload(headers, make_pdf(marker="cancelled")).json()["document"]["id"]
        assert api.client.post(f"{DOCS}/{doc_id}/cancel", headers=headers).status_code == 200
        response = api.client.get(f"{DOCS}/{doc_id}/text", headers=headers)
        assert (response.status_code, response.json()["code"]) == (409, "processing_cancelled")

    def test_a_job_completed_before_extraction_existed_asks_for_a_new_upload(
        self, api: Api
    ) -> None:
        headers = api.headers_for("ana@example.com")
        doc_id = api.upload(headers, make_pdf(marker="legacy")).json()["document"]["id"]
        with api.sessions() as session:
            job = jobs_repo.latest_for_document(session, uuid.UUID(doc_id))
            assert job is not None
            jobs_repo.start(session, job.id, redelivered=False)
            jobs_repo.transition(session, job.id, JobStatus.COMPLETED)
            session.commit()
        response = api.client.get(f"{DOCS}/{doc_id}/pages", headers=headers)
        assert (response.status_code, response.json()["code"]) == (409, "result_unavailable")


# -------------------------------------------------------------------------------- acesso
class TestAccess:
    def test_another_users_document_looks_exactly_like_one_that_does_not_exist(
        self, mixed: tuple[Api, dict[str, str], str]
    ) -> None:
        api, _, doc_id = mixed
        intruder = api.headers_for("eve@example.com")
        missing = uuid.uuid4()
        for endpoint in ("pages", "pages/1", "text", "json"):
            theirs = api.client.get(f"{DOCS}/{doc_id}/{endpoint}", headers=intruder)
            nothing = api.client.get(f"{DOCS}/{missing}/{endpoint}", headers=intruder)
            assert theirs.status_code == nothing.status_code == 404, endpoint
            assert theirs.json()["code"] == nothing.json()["code"] == "document_not_found"
            assert theirs.json()["detail"] == nothing.json()["detail"]

    def test_authentication_is_required(self, mixed: tuple[Api, dict[str, str], str]) -> None:
        api, _, doc_id = mixed
        for endpoint in ("pages", "pages/1", "text", "json"):
            response = api.client.get(f"{DOCS}/{doc_id}/{endpoint}")
            assert response.status_code == 401, endpoint
            assert response.json()["code"] == "authentication_required"

    def test_an_api_key_needs_the_read_scope(self, mixed: tuple[Api, dict[str, str], str]) -> None:
        api, headers, doc_id = mixed

        def key(*scopes: str) -> dict[str, str]:
            created = api.client.post(
                "/api/v1/api-keys", headers=headers, json={"name": "k", "scopes": list(scopes)}
            )
            assert created.status_code == 201, created.text
            return {"X-API-Key": created.json()["key"]}

        reader, writer = key("documents:read"), key("documents:write", "jobs:read")
        assert api.client.get(f"{DOCS}/{doc_id}/text", headers=reader).status_code == 200
        denied = api.client.get(f"{DOCS}/{doc_id}/text", headers=writer)
        assert (denied.status_code, denied.json()["code"]) == (403, "insufficient_scope")

    def test_admin_can_read_any_document(self, mixed: tuple[Api, dict[str, str], str]) -> None:
        api, _, doc_id = mixed
        admin = api.headers_for("root@example.com", UserRole.ADMIN)
        assert api.client.get(f"{DOCS}/{doc_id}/pages", headers=admin).status_code == 200


# ---------------------------------------------------------------------------- parâmetros
class TestPageParameter:
    @pytest.mark.parametrize("page", ["0", "-1", "abc", "1.5", "100001", "%20"])
    def test_invalid_page_numbers_are_422(
        self, mixed: tuple[Api, dict[str, str], str], page: str
    ) -> None:
        api, headers, doc_id = mixed
        response = api.client.get(f"{DOCS}/{doc_id}/pages/{page}", headers=headers)
        assert response.status_code == 422, page
        assert response.json()["code"] == "validation_error"

    def test_a_page_beyond_the_document_is_404_page_not_found(
        self, mixed: tuple[Api, dict[str, str], str]
    ) -> None:
        api, headers, doc_id = mixed
        response = api.client.get(f"{DOCS}/{doc_id}/pages/4", headers=headers)
        assert (response.status_code, response.json()["code"]) == (404, "page_not_found")
        assert "3 páginas" in response.json()["detail"]

    def test_unknown_document_id_format_is_422(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        assert api.client.get(f"{DOCS}/nao-e-uuid/text", headers=headers).status_code == 422


# ------------------------------------------------------------------------------- limpeza
def test_deleting_the_document_removes_its_page_results(
    mixed: tuple[Api, dict[str, str], str],
) -> None:
    api, headers, doc_id = mixed

    def stored_pages() -> int:
        with api.sessions() as session:
            return session.scalar(select(func.count()).select_from(PageRecord)) or 0

    assert stored_pages() == 3
    assert api.client.delete(f"{DOCS}/{doc_id}", headers=headers).status_code == 204
    assert stored_pages() == 0


def test_page_results_are_stored_as_valid_canonical_json(
    mixed: tuple[Api, dict[str, str], str],
) -> None:
    """O que está no banco é exatamente o modelo canônico (o JSONB não perde nem inventa nada)."""
    api, _, _ = mixed
    with api.sessions() as session:
        record = session.scalars(select(PageRecord).where(PageRecord.page == 1)).one()
        assert record.char_count == len(record.text)
        assert record.block_count == len(record.blocks)
        assert json.dumps(record.blocks)  # serializável
        job = session.get(Job, record.job_id)
        assert job is not None
        assert job.status is JobStatus.COMPLETED
