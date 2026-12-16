"""O orquestrador da extração diante de falhas: queda, travamento, cancelamento, reentrega.

O extrator é falso (ver `tests/fake_extractor.py`) porque o PDFium não cai nem trava sob demanda;
o banco, o armazenamento e o runner de subprocessos são os de verdade.
"""

import threading
import time
import uuid
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select

from app.domain.jobs import JobStatus
from app.domain.results import PageStatus
from app.models import Job, PageRecord
from app.repositories import jobs as jobs_repo
from app.repositories import page_results
from app.services.extraction import run_extraction
from app.services.processing import run_job
from app.storage.local import LocalStorage
from tests.factories import make_pdf
from tests.fake_extractor import FakeExtractor
from tests.integration.conftest import Api
from tests.integration.worker_helpers import wait_for

DOCS = "/api/v1/documents"


def setup_job(api: Api, marker: str, **form: Any) -> tuple[dict[str, str], str, uuid.UUID]:
    headers = api.headers_for("ana@example.com")
    response = api.upload(headers, make_pdf(pages=4, marker=marker), **form)
    assert response.status_code == 202, response.text
    doc_id: str = response.json()["document"]["id"]
    with api.sessions() as session:
        job = jobs_repo.latest_for_document(session, uuid.UUID(doc_id))
        assert job is not None
        return headers, doc_id, job.id


def run(api: Api, job_id: uuid.UUID, fake: FakeExtractor, **kwargs: object) -> dict[str, object]:
    settings = api.settings
    update = kwargs.pop("settings", None)
    if isinstance(update, dict):
        settings = settings.model_copy(update=update)  # sem validação: prazos curtos para teste
    return run_job(
        api.sessions,
        LocalStorage(api.storage_root),
        settings,
        job_id,
        extractor_script=fake.script,
        **kwargs,  # type: ignore[arg-type]
    )


def stored(api: Api, job_id: uuid.UUID) -> list[tuple[int, PageStatus, str | None]]:
    with api.sessions() as session:
        rows = session.scalars(
            select(PageRecord).where(PageRecord.job_id == job_id).order_by(PageRecord.page)
        )
        return [(r.page, r.status, (r.error or {}).get("code")) for r in rows]


def job_state(api: Api, job_id: uuid.UUID) -> Job:
    with api.sessions() as session:
        job = jobs_repo.get(session, job_id)
        assert job is not None
        return job


def test_a_crash_on_one_page_fails_only_that_page_and_the_job_still_completes(
    api: Api, tmp_path: Path
) -> None:
    headers, doc_id, job_id = setup_job(api, "crash")
    fake = FakeExtractor(tmp_path, {"2": "crash"})

    assert run(api, job_id, fake) == {"status": "completed"}

    assert stored(api, job_id) == [
        (1, PageStatus.EXTRACTED, None),
        (2, PageStatus.FAILED, "extraction_crashed"),
        (3, PageStatus.EXTRACTED, None),
        (4, PageStatus.EXTRACTED, None),
    ]
    assert [r["pages"] for r in fake.runs()] == [[1, 2, 3, 4], [3, 4]]  # recomeça depois da queda
    assert fake.alive_pids() == []

    # E o usuário enxerga a página que falhou, sem nenhum detalhe interno.
    page = api.client.get(f"{DOCS}/{doc_id}/pages/2", headers=headers).json()
    assert page["status"] == "failed"
    assert page["error"]["code"] == "extraction_crashed"
    assert page["blocks"] == []
    summary = api.client.get(f"{DOCS}/{doc_id}/pages", headers=headers).json()["summary"]
    assert summary["pages_failed"] == [2]
    assert summary["complete"] is False
    text = api.client.get(f"{DOCS}/{doc_id}/text", headers=headers)
    assert text.headers["x-result-complete"] == "false"
    assert text.text.split("\f")[1] == ""  # a página 2 mantém o lugar, vazia

    stage = job_state(api, job_id).details["stages"][1]  # type: ignore[index]
    assert stage["pages_failed"] == [{"page": 2, "code": "extraction_crashed"}]


def test_a_hung_page_is_killed_at_the_timeout_and_the_rest_continues(
    api: Api, tmp_path: Path
) -> None:
    _, _, job_id = setup_job(api, "hang")
    fake = FakeExtractor(tmp_path, {"3": "hang"})
    started = time.monotonic()

    assert run(api, job_id, fake, settings={"extractor_page_timeout_seconds": 1}) == {
        "status": "completed"
    }

    assert time.monotonic() - started < 30
    assert stored(api, job_id) == [
        (1, PageStatus.EXTRACTED, None),
        (2, PageStatus.EXTRACTED, None),
        (3, PageStatus.FAILED, "extraction_timeout"),
        (4, PageStatus.EXTRACTED, None),
    ]
    assert fake.alive_pids() == []


def test_when_every_page_fails_the_job_fails_and_leaves_no_results(
    api: Api, tmp_path: Path
) -> None:
    _, _, job_id = setup_job(api, "allfail", pages="1-2")
    fake = FakeExtractor(tmp_path, {"1": "crash", "2": "crash"})

    assert run(api, job_id, fake) == {"status": "failed"}

    job = job_state(api, job_id)
    assert job.status is JobStatus.FAILED
    assert job.error_code == "extraction_failed"
    assert "nenhuma página" in (job.error_message or "")
    assert stored(api, job_id) == []


def test_a_file_the_extractor_cannot_open_fails_the_job_with_its_reason(
    api: Api, tmp_path: Path
) -> None:
    _, _, job_id = setup_job(api, "fatal")
    fake = FakeExtractor(tmp_path, fatal="encrypted_pdf")

    assert run(api, job_id, fake) == {"status": "failed"}

    job = job_state(api, job_id)
    assert (job.status, job.error_code) == (JobStatus.FAILED, "encrypted_pdf")
    assert "senha" in (job.error_message or "")
    assert stored(api, job_id) == []


def test_the_pipeline_deadline_stops_the_job_and_discards_partial_results(
    api: Api, tmp_path: Path
) -> None:
    _, _, job_id = setup_job(api, "deadline")
    fake = FakeExtractor(tmp_path, {"3": "hang"})

    result = run(
        api,
        job_id,
        fake,
        settings={"pipeline_timeout_seconds": 3, "extractor_page_timeout_seconds": 30},
    )

    assert result == {"status": "failed"}
    job = job_state(api, job_id)
    assert job.error_code == "pipeline_timeout"
    assert stored(api, job_id) == []  # as páginas 1 e 2 já tinham sido gravadas e foram descartadas
    assert fake.alive_pids() == []


def test_cancelling_midway_stops_the_extractor_and_keeps_no_partial_results(
    api: Api, tmp_path: Path
) -> None:
    headers, doc_id, job_id = setup_job(api, "cancel")
    fake = FakeExtractor(tmp_path, {"2": "slow", "3": "slow", "4": "slow"}, slow_seconds=3)
    outcome: dict[str, object] = {}
    worker = threading.Thread(target=lambda: outcome.update(run(api, job_id, fake)))
    worker.start()
    try:
        # O andamento aparece enquanto o job roda: a página 1 saiu e a 2 está demorando.
        def progress() -> dict[str, object] | None:
            details = job_state(api, job_id).details or {}
            done = (details.get("progress") or {}).get("done", 0)
            return details["progress"] if done >= 1 else None

        assert progress() is not None or wait_for(progress, timeout=20)
        seen = api.client.get(f"{DOCS}/{doc_id}/status", headers=headers).json()
        assert seen["status"] == "running"
        assert seen["job"]["details"]["progress"]["stage"] == "native_extraction"
        assert seen["job"]["details"]["progress"]["total"] == 4

        cancelled = api.client.post(f"{DOCS}/{doc_id}/cancel", headers=headers)
        assert cancelled.status_code == 200, cancelled.text
    finally:
        worker.join(timeout=30)

    assert not worker.is_alive(), "o job continuou rodando depois do cancelamento"
    assert outcome == {"skipped": True}
    job = job_state(api, job_id)
    assert job.status is JobStatus.CANCELLED  # o cancelamento do usuário não foi sobrescrito
    assert stored(api, job_id) == []
    assert fake.alive_pids() == []  # o extrator foi morto, não ficou órfão
    assert api.client.get(f"{DOCS}/{doc_id}/text", headers=headers).json()["code"] == (
        "processing_cancelled"
    )


def test_a_redelivered_job_starts_over_without_mixing_old_and_new_pages(
    api: Api, tmp_path: Path
) -> None:
    """O worker morreu no meio: a mensagem volta, e o que a tentativa anterior gravou não conta."""
    _, _, job_id = setup_job(api, "redelivery")
    fake = FakeExtractor(tmp_path)
    with api.sessions() as session:
        jobs_repo.start(session, job_id, redelivered=False)  # a 1ª tentativa estava rodando...
        stale = next(iter(_synthetic_pages(2)))
        page_results.save(session, job_id, stale)  # ...e gravou isto antes de morrer
        session.commit()
    assert stored(api, job_id)[0][0] == 99

    assert run(api, job_id, fake, redelivered=True) == {"status": "completed"}

    assert [page for page, _, _ in stored(api, job_id)] == [1, 2, 3, 4]  # a página 99 sumiu
    assert job_state(api, job_id).attempts == 2


def test_an_already_finished_job_is_not_extracted_again(api: Api, tmp_path: Path) -> None:
    _, _, job_id = setup_job(api, "once")
    fake = FakeExtractor(tmp_path)
    assert run(api, job_id, fake) == {"status": "completed"}
    runs_after_first = len(fake.runs())

    assert run(api, job_id, fake, redelivered=True) == {"skipped": True}
    assert len(fake.runs()) == runs_after_first


def _synthetic_pages(count: int):  # type: ignore[no-untyped-def]
    from app.domain.results import EngineRef
    from app.pipeline.extraction.assemble import build_page_result
    from tests.pipeline_helpers import raw_line, raw_page

    for _ in range(count):
        yield build_page_result(
            raw_page([raw_line("resto de uma tentativa anterior", (0, 0, 100, 10))], page=99),
            EngineRef(name="fake", version="0"),
        )


def test_cancelling_right_after_the_last_page_leaves_no_orphan_results(
    api: Api, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A corrida mais estreita: todas as páginas gravadas, e o cancelamento chega antes de o job
    ser marcado como concluído. O cancelamento vence, e nada do que foi extraído fica para trás."""
    headers, doc_id, job_id = setup_job(api, "late-cancel")
    fake = FakeExtractor(tmp_path)
    real = run_extraction

    def extract_then_cancel(*args: Any, **kwargs: Any) -> Any:
        outcome = real(*args, **kwargs)
        assert len(stored(api, job_id)) == 4  # tudo já está gravado...
        cancelled = api.client.post(f"{DOCS}/{doc_id}/cancel", headers=headers)
        assert cancelled.status_code == 200, cancelled.text  # ...e então o usuário cancela
        return outcome

    monkeypatch.setattr("app.services.processing.run_extraction", extract_then_cancel)

    assert run(api, job_id, fake) == {"skipped": True}

    assert job_state(api, job_id).status is JobStatus.CANCELLED
    assert stored(api, job_id) == []
