"""API -> Postgres/Redis -> worker real -> estado final. Sem eager mode, sem fila em memória."""

import hashlib
from collections.abc import Callable
from pathlib import Path

from tests.factories import REAL_PDF, make_pdf
from tests.integration.conftest import Api
from tests.integration.worker_helpers import (
    WorkerHandle,
    running_worker,
    wait_for,
    wait_until_worker_answers,
)

DOCS = "/api/v1/documents"
FINAL = {"completed", "failed", "cancelled"}


def _status(api: Api, headers: dict[str, str], doc_id: str) -> dict[str, object]:
    response = api.client.get(f"{DOCS}/{doc_id}/status", headers=headers)
    assert response.status_code == 200, response.text
    body: dict[str, object] = response.json()
    return body


def _wait_final(api: Api, headers: dict[str, str], doc_id: str) -> dict[str, object]:
    def check() -> dict[str, object] | None:
        state = _status(api, headers, doc_id)
        return state if state["status"] in FINAL else None

    result: dict[str, object] = wait_for(check, timeout=60)
    return result


def _events(worker: WorkerHandle, name: str) -> list[dict[str, object]]:
    return [e for e in worker.log_events() if e.get("event") == name]


def _start_worker(api: Api, redis_url: str, db_url: str, tmp_path: Path):  # type: ignore[no-untyped-def]
    manager = running_worker(redis_url, db_url, tmp_path / "worker.log", api.storage_root)
    worker = manager.__enter__()
    wait_until_worker_answers(api.celery, worker.process)
    return manager, worker


def test_the_real_mixed_document_goes_through_the_whole_pipeline(
    make_api: Callable[..., Api], redis_url: str, migrated_db: str, tmp_path: Path
) -> None:
    api = make_api()
    headers = api.headers_for("ana@example.com")
    original = REAL_PDF.read_bytes()
    uploaded = api.upload(
        headers, original, "teste.pdf", extra_headers={"X-Request-ID": "e2e-request-0001"}
    )
    assert uploaded.status_code == 202, uploaded.text
    doc_id = uploaded.json()["document"]["id"]
    assert _status(api, headers, doc_id)["status"] == "queued"  # ainda não há worker

    manager, worker = _start_worker(api, redis_url, migrated_db, tmp_path)
    try:
        final = _wait_final(api, headers, doc_id)
        assert final["status"] == "completed", final

        job = final["job"]
        assert isinstance(job, dict)
        assert job["status"] == "completed"
        assert job["attempts"] == 1
        assert job["error_code"] is None
        assert job["started_at"] is not None
        assert job["finished_at"] is not None
        stages = job["details"]["stages"]
        assert [(s["name"], s["status"]) for s in stages] == [
            ("integrity_check", "completed"),
            ("native_extraction", "completed"),
        ]
        # A página digital usa texto nativo; as duas imagens passam pelo OCR real.
        assert stages[1]["pages_by_status"] == {"extracted": 3}
        assert stages[1]["pages_needing_ocr"] == []

        # O status do documento acompanha o do job, e o original continua idêntico ao enviado.
        document = api.client.get(f"{DOCS}/{doc_id}", headers=headers).json()
        assert document["status"] == "completed"
        downloaded = api.client.get(f"{DOCS}/{doc_id}/original", headers=headers)
        assert (
            hashlib.sha256(downloaded.content).hexdigest() == hashlib.sha256(original).hexdigest()
        )

        # E o resultado está legível pela API, produzido pelo worker (não por este processo).
        pages = api.client.get(f"{DOCS}/{doc_id}/pages", headers=headers).json()["items"]
        assert [(p["page"], p["classification"]) for p in pages] == [
            (1, "digital"),
            (2, "scanned"),
            (3, "scanned"),
        ]
        text = api.client.get(f"{DOCS}/{doc_id}/text", headers=headers)
        assert text.text.startswith("Presidente: Dep. Themistocles Filho")
        assert text.headers["x-result-complete"] == "true"
        for number in (2, 3):
            page = api.client.get(f"{DOCS}/{doc_id}/pages/{number}", headers=headers).json()
            assert any(block["source"] == "ocr" for block in page["blocks"])
        inventory = api.client.get("/api/v1/engines", headers=headers)
        assert inventory.status_code == 200
        assert any(
            engine["name"] == "rapidocr" and engine["available"]
            for item in inventory.json()["workers"]
            for engine in item["engines"]
        )

        # O request_id da requisição HTTP aparece nos logs do worker: dá para seguir o pedido.
        started = _events(worker, "job_started")
        assert started
        assert started[0]["request_id"] == "e2e-request-0001"
        assert started[0]["job_id"] == job["id"]
        assert api.queue_length() == 0
    finally:
        assert worker.stop() == 0
        manager.__exit__(None, None, None)
    assert not _events(worker, "job_crashed")


def test_a_tampered_original_fails_the_job_with_a_clear_error(
    make_api: Callable[..., Api], redis_url: str, migrated_db: str, tmp_path: Path
) -> None:
    api = make_api()
    headers = api.headers_for("ana@example.com")
    doc_id = api.upload(headers, make_pdf(marker="tamper")).json()["document"]["id"]
    stored = api.storage_root / "documents" / doc_id / "original"
    data = bytearray(stored.read_bytes())
    data[20] ^= 0xFF  # mesmo tamanho, conteúdo diferente
    stored.write_bytes(bytes(data))

    manager, worker = _start_worker(api, redis_url, migrated_db, tmp_path)
    try:
        final = _wait_final(api, headers, doc_id)
    finally:
        worker.stop()
        manager.__exit__(None, None, None)

    assert final["status"] == "failed"
    job = final["job"]
    assert isinstance(job, dict)
    assert job["error_code"] == "integrity_mismatch"
    assert "corresponde" in job["error_message"]
    assert job["finished_at"] is not None


def test_a_missing_original_fails_the_job_instead_of_crashing_the_worker(
    make_api: Callable[..., Api], redis_url: str, migrated_db: str, tmp_path: Path
) -> None:
    api = make_api()
    headers = api.headers_for("ana@example.com")
    doc_id = api.upload(headers, make_pdf(marker="missing")).json()["document"]["id"]
    (api.storage_root / "documents" / doc_id / "original").unlink()

    manager, worker = _start_worker(api, redis_url, migrated_db, tmp_path)
    try:
        final = _wait_final(api, headers, doc_id)
        job = final["job"]
        assert isinstance(job, dict)
        assert final["status"] == "failed"
        assert job["error_code"] == "original_missing"
        # O worker continua vivo e processa o próximo documento normalmente.
        other = api.upload(headers, make_pdf(marker="next")).json()["document"]["id"]
        assert _wait_final(api, headers, other)["status"] == "completed"
    finally:
        assert worker.stop() == 0
        manager.__exit__(None, None, None)


def test_a_cancelled_job_is_never_executed(
    make_api: Callable[..., Api], redis_url: str, migrated_db: str, tmp_path: Path
) -> None:
    api = make_api()
    headers = api.headers_for("ana@example.com")
    doc_id = api.upload(headers, make_pdf(marker="cancel")).json()["document"]["id"]
    assert api.client.post(f"{DOCS}/{doc_id}/cancel", headers=headers).status_code == 200

    manager, worker = _start_worker(api, redis_url, migrated_db, tmp_path)
    try:
        wait_for(lambda: _events(worker, "job_skipped"))
        state = _status(api, headers, doc_id)
        job = state["job"]
        assert isinstance(job, dict)
        assert state["status"] == "cancelled"
        assert job["status"] == "cancelled"
        assert job["attempts"] == 0
        assert job["started_at"] is None
        assert api.queue_length() == 0  # a mensagem foi consumida, não ficou presa na fila
    finally:
        assert worker.stop() == 0
        manager.__exit__(None, None, None)


def test_a_document_deleted_before_processing_is_skipped_quietly(
    make_api: Callable[..., Api], redis_url: str, migrated_db: str, tmp_path: Path
) -> None:
    api = make_api()
    headers = api.headers_for("ana@example.com")
    doc_id = api.upload(headers, make_pdf(marker="deleted")).json()["document"]["id"]
    assert api.client.delete(f"{DOCS}/{doc_id}", headers=headers).status_code == 204

    manager, worker = _start_worker(api, redis_url, migrated_db, tmp_path)
    try:
        wait_for(lambda: _events(worker, "job_skipped"))
        # Depois de um job órfão, o worker segue saudável.
        other = api.upload(headers, make_pdf(marker="alive")).json()["document"]["id"]
        assert _wait_final(api, headers, other)["status"] == "completed"
    finally:
        assert worker.stop() == 0
        manager.__exit__(None, None, None)
    assert not _events(worker, "job_crashed")


def test_a_burst_of_documents_all_reach_a_final_state(
    make_api: Callable[..., Api], redis_url: str, migrated_db: str, tmp_path: Path
) -> None:
    api = make_api()
    headers = api.headers_for("ana@example.com")
    ids = [
        api.upload(headers, make_pdf(pages=1 + i % 3, marker=f"burst{i}")).json()["document"]["id"]
        for i in range(8)
    ]
    assert api.queue_length() == 8

    manager, worker = _start_worker(api, redis_url, migrated_db, tmp_path)
    try:
        states = [_wait_final(api, headers, doc_id)["status"] for doc_id in ids]
    finally:
        assert worker.stop() == 0
        manager.__exit__(None, None, None)
    assert states == ["completed"] * 8
    assert api.queue_length() == 0
