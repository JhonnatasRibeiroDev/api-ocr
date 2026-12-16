"""Garantias que vivem no banco, não no código: unicidade, cascatas, CHECKs, transições."""

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.domain.jobs import JobStatus
from app.models import Document, Job, User
from app.repositories import documents, jobs
from tests.integration.conftest import Api

RUNNING = frozenset({JobStatus.RUNNING})


def make_document(api: Api, owner: User, sha: str = "a" * 64) -> tuple[Document, Job]:
    document_id = uuid.uuid4()
    with api.sessions() as session:
        document = documents.create(
            session,
            id=document_id,
            owner_id=owner.id,
            filename="a.pdf",
            kind="pdf",
            content_type="application/pdf",
            size_bytes=1,
            sha256=sha,
            storage_key=f"documents/{document_id}/original",
            page_count=1,
            options={},
            status=JobStatus.QUEUED,
        )
        job = jobs.create(session, document_id=document.id, owner_id=owner.id, request_id=None)
        session.commit()
        return document, job


def current_status(api: Api, job_id: uuid.UUID) -> tuple[str, str]:
    with api.sessions() as session:
        row = session.execute(
            text(
                "SELECT j.status, d.status FROM jobs j JOIN documents d ON d.id = j.document_id"
                " WHERE j.id = :j"
            ),
            {"j": job_id},
        ).one()
    return row[0], row[1]


class TestConstraints:
    def test_the_same_content_cannot_be_stored_twice_for_one_owner(self, api: Api) -> None:
        ana = api.create_user("ana@example.com")
        make_document(api, ana)
        with pytest.raises(IntegrityError, match="uq_documents_owner_id_sha256"):
            make_document(api, ana)

    def test_two_owners_may_hold_the_same_content(self, api: Api) -> None:
        make_document(api, api.create_user("ana@example.com"))
        make_document(api, api.create_user("bia@example.com"))

    def test_duplicate_emails_are_refused_by_the_database(self, api: Api) -> None:
        api.create_user("ana@example.com")
        with api.sessions() as session, pytest.raises(IntegrityError):
            session.execute(
                text(
                    "INSERT INTO users (id, email, password_hash, role, is_active)"
                    " VALUES (gen_random_uuid(), 'ana@example.com', 'x', 'user', true)"
                )
            )

    @pytest.mark.parametrize(
        ("table", "column", "value"),
        [
            ("documents", "status", "inventado"),
            ("jobs", "status", "DONE"),
            ("users", "role", "root"),
        ],
    )
    def test_enum_columns_reject_unknown_values(
        self, api: Api, table: str, column: str, value: str
    ) -> None:
        make_document(api, api.create_user("ana@example.com"))
        with api.sessions() as session, pytest.raises(IntegrityError):
            # tabela e coluna vêm da lista de parâmetros acima, nunca de entrada externa
            session.execute(text(f"UPDATE {table} SET {column} = :v"), {"v": value})  # noqa: S608

    def test_foreign_keys_refuse_orphans(self, api: Api) -> None:
        api.create_user("ana@example.com")
        with api.sessions() as session, pytest.raises(IntegrityError):
            session.execute(
                text(
                    "INSERT INTO jobs (id, document_id, owner_id, status, attempts)"
                    " VALUES (gen_random_uuid(), gen_random_uuid(), gen_random_uuid(), 'queued', 0)"
                )
            )

    def test_deleting_a_user_removes_everything_they_own(self, api: Api) -> None:
        ana = api.create_user("ana@example.com")
        make_document(api, ana)
        headers = api.headers_for("ana@example.com")
        api.client.post(
            "/api/v1/api-keys", headers=headers, json={"name": "k", "scopes": ["jobs:read"]}
        )
        with api.sessions() as session:
            session.execute(text("DELETE FROM users WHERE id = :u"), {"u": ana.id})
            session.commit()
            counts = session.execute(
                text(
                    "SELECT (SELECT count(*) FROM documents), (SELECT count(*) FROM jobs),"
                    " (SELECT count(*) FROM api_keys), (SELECT count(*) FROM refresh_tokens)"
                )
            ).one()
        assert tuple(counts) == (0, 0, 0, 0)

    def test_timestamps_are_stored_with_timezone(self, api: Api) -> None:
        make_document(api, api.create_user("ana@example.com"))
        with api.sessions() as session:
            kinds = session.execute(
                text(
                    "SELECT data_type FROM information_schema.columns"
                    " WHERE table_name IN ('documents', 'jobs') AND column_name LIKE '%\\_at'"
                )
            ).scalars().all()  # fmt: skip
        assert kinds
        assert set(kinds) == {"timestamp with time zone"}


class TestStateMachineAtomicity:
    def test_only_one_of_many_concurrent_workers_claims_a_job(self, api: Api) -> None:
        _, job = make_document(api, api.create_user("ana@example.com"))
        barrier = threading.Barrier(8)

        def claim(_: int) -> bool:
            with api.sessions() as session:
                barrier.wait()
                claimed = jobs.start(session, job.id, redelivered=False)
                session.commit()
                return claimed is not None

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(claim, range(8)))

        assert results.count(True) == 1
        with api.sessions() as session:
            stored = session.get(Job, job.id)
            assert stored is not None
            assert stored.status is JobStatus.RUNNING
            assert stored.attempts == 1

    def test_finishing_and_cancelling_at_the_same_time_has_exactly_one_winner(
        self, api: Api
    ) -> None:
        for round_ in range(10):  # várias rodadas: a corrida precisa acontecer de verdade
            owner = api.create_user(f"u{round_}@example.com")
            _, job = make_document(api, owner, sha=f"{round_:064d}")
            with api.sessions() as session:
                jobs.start(session, job.id, redelivered=False)
                session.commit()
            barrier = threading.Barrier(2)

            def settle(
                target: JobStatus, job_id: uuid.UUID = job.id, gate: threading.Barrier = barrier
            ) -> bool:
                with api.sessions() as session:
                    gate.wait()
                    won = jobs.transition(
                        session, job_id, target, from_states=RUNNING, finished_at=datetime.now(UTC)
                    )
                    session.commit()
                    return won is not None

            with ThreadPoolExecutor(max_workers=2) as pool:
                finished = pool.submit(settle, JobStatus.COMPLETED)
                cancelled = pool.submit(settle, JobStatus.CANCELLED)
                outcomes = [finished.result(), cancelled.result()]

            assert outcomes.count(True) == 1, f"rodada {round_}: {outcomes}"
            job_status, document_status = current_status(api, job.id)
            assert job_status == document_status  # o documento nunca diverge do job
            assert job_status == ("completed" if outcomes[0] else "cancelled")

    @pytest.mark.parametrize("final", [JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED])
    def test_final_states_never_move_again(self, api: Api, final: JobStatus) -> None:
        _, job = make_document(api, api.create_user("ana@example.com"))
        with api.sessions() as session:
            jobs.start(session, job.id, redelivered=False)
            jobs.transition(session, job.id, final, from_states=RUNNING)
            session.commit()
            for target in JobStatus:
                assert jobs.transition(session, job.id, target) is None, target
            assert jobs.start(session, job.id, redelivered=True) is None
            session.commit()
        assert current_status(api, job.id) == (final.value, final.value)

    def test_a_redelivered_message_resumes_a_running_job_but_a_fresh_one_does_not(
        self, api: Api
    ) -> None:
        _, job = make_document(api, api.create_user("ana@example.com"))
        with api.sessions() as session:
            assert jobs.start(session, job.id, redelivered=False) is not None
            assert jobs.start(session, job.id, redelivered=False) is None  # duplicata: ignora
            resumed = jobs.start(session, job.id, redelivered=True)  # worker morreu: retoma
            session.commit()
            assert resumed is not None
            assert resumed.attempts == 2
