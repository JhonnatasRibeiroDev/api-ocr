import hashlib
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from celery import Celery
from sqlalchemy import text

from app.domain.users import UserRole
from app.workers.celery_app import create_celery_app
from tests.conftest import make_settings
from tests.factories import REAL_PDF, make_jpeg, make_pdf, make_png, make_tiff
from tests.integration.conftest import Api

DOCS = "/api/v1/documents"


def _batch(api: Api, headers: dict[str, str], files: list[tuple[str, bytes, str]]):  # type: ignore[no-untyped-def]
    return api.client.post(
        f"{DOCS}/batch",
        headers=headers,
        files=[("files", (name, content, ctype)) for name, content, ctype in files],
    )


class TestUpload:
    def test_accepts_a_pdf_stores_it_and_queues_one_job(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        content = make_pdf(pages=2, marker="a")
        response = api.upload(headers, content, "Relatório.pdf")

        assert response.status_code == 202, response.text
        body = response.json()
        document, job = body["document"], body["job"]
        assert body["duplicate"] is False
        assert document["filename"] == "Relatório.pdf"
        assert document["kind"] == "pdf"
        assert document["content_type"] == "application/pdf"
        assert document["size_bytes"] == len(content)
        assert document["sha256"] == hashlib.sha256(content).hexdigest()
        assert document["page_count"] == 2
        assert document["status"] == "queued"
        assert job["status"] == "queued"
        assert job["document_id"] == document["id"]
        assert response.headers["location"] == f"{DOCS}/{document['id']}"

        assert api.queue_length() == 1
        assert api.stored_files() == {f"documents/{document['id']}/original"}
        stored = api.storage_root / "documents" / document["id"] / "original"
        assert stored.read_bytes() == content

    def test_internal_storage_details_are_never_exposed(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        response = api.upload(headers, make_pdf(marker="leak"))
        assert "storage_key" not in response.text
        assert str(api.storage_root) not in response.text

    def test_the_real_mixed_document_is_accepted(self, api: Api) -> None:
        """O teste.pdf do projeto: página 1 digital, páginas 2 e 3 escaneadas."""
        headers = api.headers_for("ana@example.com")
        response = api.upload(headers, REAL_PDF.read_bytes(), "teste.pdf")
        assert response.status_code == 202, response.text
        assert response.json()["document"]["page_count"] == 3

    @pytest.mark.parametrize(
        ("factory", "kind", "mime"),
        [
            (make_png, "png", "image/png"),
            (make_jpeg, "jpeg", "image/jpeg"),
            (make_tiff, "tiff", "image/tiff"),
        ],
    )
    def test_accepts_images(self, api: Api, factory, kind: str, mime: str) -> None:  # type: ignore[no-untyped-def]
        headers = api.headers_for("ana@example.com")
        response = api.upload(headers, factory(marker=kind), f"scan.{kind}", mime)
        assert response.status_code == 202, response.text
        assert response.json()["document"]["kind"] == kind
        assert response.json()["document"]["content_type"] == mime

    def test_a_multi_frame_tiff_counts_each_frame_as_a_page(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        response = api.upload(headers, make_tiff(frames=3), "lote.tiff", "image/tiff")
        assert response.status_code == 202
        assert response.json()["document"]["page_count"] == 3

    def test_processing_options_are_validated_and_stored(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        response = api.upload(
            headers,
            make_pdf(pages=4, marker="o"),
            language="por+eng",
            dpi=200,
            engine="tesseract",
            fallback="false",
            pages="1-2,4",
            tables="false",
        )
        assert response.status_code == 202, response.text
        assert response.json()["document"]["options"] == {
            "language": "por+eng",
            "dpi": 200,
            "engine": "tesseract",
            "fallback": False,
            "pages": "1-2,4",
            "tables": False,
        }

    @pytest.mark.parametrize(
        "form",
        [
            {"dpi": 71},
            {"dpi": 601},
            {"language": "pt"},
            {"language": "por;rm -rf"},
            {"engine": "inventado"},
            {"pages": "abc"},
            {"pages": "0-3"},
            {"pages": "3-1"},
            {"unknown_option": "x"},
        ],
    )
    def test_invalid_options_are_422(self, api: Api, form: dict[str, Any]) -> None:
        headers = api.headers_for("ana@example.com")
        assert api.upload(headers, make_pdf(marker="bad"), **form).status_code == 422
        assert api.queue_length() == 0
        assert api.stored_files() == set()

    def test_selecting_a_page_that_does_not_exist_is_422(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        response = api.upload(headers, make_pdf(pages=2, marker="p"), pages="1-5")
        assert response.status_code == 422
        assert response.json()["code"] == "invalid_pages"
        assert api.queue_length() == 0
        assert api.stored_files() == set()

    def test_the_request_id_follows_the_upload_into_the_job(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        response = api.upload(
            headers, make_pdf(marker="rid"), extra_headers={"X-Request-ID": "req-abc-123"}
        )
        assert response.headers["x-request-id"] == "req-abc-123"
        assert response.json()["job"]["request_id"] == "req-abc-123"

    def test_without_credentials_nothing_is_stored(self, api: Api) -> None:
        response = api.upload({}, make_pdf(marker="anon"))
        assert response.status_code == 401
        assert api.queue_length() == 0
        assert api.stored_files() == set()


class TestDeduplication:
    def test_same_content_from_the_same_user_creates_nothing_new(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        content = make_pdf(marker="dup")
        first = api.upload(headers, content, "a.pdf")
        second = api.upload(headers, content, "outro-nome.pdf")

        assert first.status_code == 202
        assert second.status_code == 200
        assert second.json()["duplicate"] is True
        assert second.json()["document"]["id"] == first.json()["document"]["id"]
        assert second.json()["job"]["id"] == first.json()["job"]["id"]
        assert api.queue_length() == 1
        assert len(api.stored_files()) == 1

    def test_dedup_never_crosses_users(self, api: Api) -> None:
        """Se cruzasse, o 200 revelaria que outra pessoa já enviou este exato arquivo."""
        ana, bia = api.headers_for("ana@example.com"), api.headers_for("bia@example.com")
        content = make_pdf(marker="shared")
        first = api.upload(ana, content)
        second = api.upload(bia, content)

        assert second.status_code == 202
        assert second.json()["duplicate"] is False
        assert second.json()["document"]["id"] != first.json()["document"]["id"]
        assert api.queue_length() == 2


class TestIdempotency:
    def test_replaying_the_same_request_returns_the_original_without_new_work(
        self, api: Api
    ) -> None:
        headers = api.headers_for("ana@example.com")
        content = make_pdf(marker="idem")
        first = api.upload(headers, content, extra_headers={"Idempotency-Key": "chave-1"})
        replay = api.upload(headers, content, extra_headers={"Idempotency-Key": "chave-1"})

        assert first.status_code == 202
        assert replay.status_code == 202
        assert replay.headers["idempotent-replayed"] == "true"
        assert "idempotent-replayed" not in first.headers
        assert replay.json()["document"]["id"] == first.json()["document"]["id"]
        assert replay.json()["job"]["id"] == first.json()["job"]["id"]
        assert api.queue_length() == 1

    def test_reusing_a_key_for_a_different_file_is_rejected(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        api.upload(headers, make_pdf(marker="i1"), extra_headers={"Idempotency-Key": "k"})
        response = api.upload(
            headers, make_pdf(marker="i2"), extra_headers={"Idempotency-Key": "k"}
        )
        assert response.status_code == 422
        assert response.json()["code"] == "idempotency_key_reused"
        assert api.queue_length() == 1

    def test_reusing_a_key_with_different_options_is_rejected(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        content = make_pdf(marker="io")
        api.upload(headers, content, extra_headers={"Idempotency-Key": "k"}, dpi=300)
        response = api.upload(headers, content, extra_headers={"Idempotency-Key": "k"}, dpi=150)
        assert response.status_code == 422
        assert response.json()["code"] == "idempotency_key_reused"

    def test_keys_are_scoped_per_user(self, api: Api) -> None:
        ana, bia = api.headers_for("ana@example.com"), api.headers_for("bia@example.com")
        a = api.upload(ana, make_pdf(marker="ia"), extra_headers={"Idempotency-Key": "mesma"})
        b = api.upload(bia, make_pdf(marker="ib"), extra_headers={"Idempotency-Key": "mesma"})
        assert a.status_code == b.status_code == 202
        assert a.json()["document"]["id"] != b.json()["document"]["id"]

    def test_an_expired_key_can_be_used_again(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        api.upload(headers, make_pdf(marker="e1"), extra_headers={"Idempotency-Key": "k"})
        with api.sessions() as session:
            session.execute(
                text("UPDATE idempotency_keys SET created_at = :t"),
                {"t": datetime.now(UTC) - timedelta(hours=25)},
            )
            session.commit()
        response = api.upload(
            headers, make_pdf(marker="e2"), extra_headers={"Idempotency-Key": "k"}
        )
        assert response.status_code == 202

    @pytest.mark.parametrize("key", ["x" * 256, ""])
    def test_malformed_keys_are_422(self, api: Api, key: str) -> None:
        headers = api.headers_for("ana@example.com")
        response = api.upload(
            headers, make_pdf(marker="mk"), extra_headers={"Idempotency-Key": key}
        )
        assert response.status_code == 422
        assert api.queue_length() == 0


class TestQueueFailure:
    def test_when_the_broker_is_down_the_upload_fails_cleanly_and_leaves_nothing_behind(
        self, make_api: Callable[..., Api]
    ) -> None:
        """503 honesto, sem documento órfão nem arquivo esquecido: o cliente pode tentar de novo."""
        broken: Celery = create_celery_app(make_settings(redis_url="redis://:x@127.0.0.1:1/0"))
        api = make_api(celery=broken)
        headers = api.headers_for("ana@example.com")
        content = make_pdf(marker="down")

        response = api.upload(headers, content)

        assert response.status_code == 503
        assert response.json()["code"] == "queue_unavailable"
        assert response.headers["retry-after"] == "5"
        assert api.stored_files() == set()
        with api.sessions() as session:
            documents = session.execute(text("SELECT count(*) FROM documents")).scalar_one()
            jobs = session.execute(text("SELECT count(*) FROM jobs")).scalar_one()
        assert documents == jobs == 0

        # A mesma pessoa, com a fila de volta, consegue reenviar o mesmo arquivo.
        healthy = make_api()
        retry = healthy.upload(healthy.headers_for("ana@example.com"), content)
        assert retry.status_code == 202


class TestReading:
    def test_get_status_and_list(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        uploaded = api.upload(headers, make_pdf(marker="r")).json()
        doc_id = uploaded["document"]["id"]

        assert api.client.get(f"{DOCS}/{doc_id}", headers=headers).json()["id"] == doc_id
        status = api.client.get(f"{DOCS}/{doc_id}/status", headers=headers).json()
        assert status["document_id"] == doc_id
        assert status["status"] == "queued"
        assert status["job"]["id"] == uploaded["job"]["id"]
        listing = api.client.get(DOCS, headers=headers).json()
        assert listing["total"] == 1
        assert listing["items"][0]["id"] == doc_id
        job = api.client.get(f"/api/v1/jobs/{uploaded['job']['id']}", headers=headers)
        assert job.status_code == 200
        assert job.json()["document_id"] == doc_id

    def test_filters_search_and_sorting(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        small = api.upload(headers, make_pdf(marker="s"), "balanço_2024.pdf").json()["document"]
        big = api.upload(headers, make_pdf(pages=8, marker="b" * 400), "RELATÓRIO.pdf").json()[
            "document"
        ]

        def names(query: str) -> list[str]:
            response = api.client.get(f"{DOCS}?{query}", headers=headers)
            assert response.status_code == 200, response.text
            return [d["filename"] for d in response.json()["items"]]

        assert names("q=relat") == ["RELATÓRIO.pdf"]  # sem diferenciar maiúsculas
        assert names("q=_") == ["balanço_2024.pdf"]  # '_' é literal, não curinga do LIKE
        assert names("q=%25") == []  # '%' também
        assert names(f"sha256={big['sha256'].upper()}") == ["RELATÓRIO.pdf"]
        assert names("status=queued") == ["RELATÓRIO.pdf", "balanço_2024.pdf"]
        assert names("status=completed") == []
        assert names("sort=size_bytes") == ["balanço_2024.pdf", "RELATÓRIO.pdf"]
        assert names("sort=-size_bytes") == ["RELATÓRIO.pdf", "balanço_2024.pdf"]
        assert names("sort=filename") == ["balanço_2024.pdf", "RELATÓRIO.pdf"]
        future = (datetime.now(UTC) + timedelta(days=1)).isoformat().replace("+00:00", "Z")
        assert names(f"created_from={future}") == []
        assert small["id"] != big["id"]

    @pytest.mark.parametrize(
        "query",
        ["sort=password_hash", "sort=created_at;drop table documents", "status=inventado",
         "sha256=xyz", "limit=0", "limit=101", "created_from=ontem", f"q={'x' * 101}"],
    )  # fmt: skip
    def test_bad_query_parameters_are_422_and_never_reach_sql(self, api: Api, query: str) -> None:
        headers = api.headers_for("ana@example.com")
        assert api.client.get(f"{DOCS}?{query}", headers=headers).status_code == 422

    def test_malformed_ids_are_422_and_unknown_ids_are_404(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        assert api.client.get(f"{DOCS}/nao-e-uuid", headers=headers).status_code == 422
        missing = api.client.get(f"{DOCS}/00000000-0000-4000-8000-000000000000", headers=headers)
        assert missing.status_code == 404
        assert missing.json()["code"] == "document_not_found"


class TestOwnership:
    """BOLA/IDOR: o id de um documento alheio nunca pode funcionar nem confirmar que existe."""

    def _setup(self, api: Api) -> tuple[dict[str, str], dict[str, str], dict[str, str], str, str]:
        ana, bia = api.headers_for("ana@example.com"), api.headers_for("bia@example.com")
        admin = api.headers_for("admin@example.com", UserRole.ADMIN)
        uploaded = api.upload(ana, make_pdf(marker="owner")).json()
        return ana, bia, admin, uploaded["document"]["id"], uploaded["job"]["id"]

    @pytest.mark.parametrize(
        ("method", "suffix"),
        [
            ("GET", ""),
            ("GET", "/status"),
            ("GET", "/original"),
            ("DELETE", ""),
            ("POST", "/cancel"),
        ],
    )
    def test_another_users_document_is_a_404_on_every_route(
        self, api: Api, method: str, suffix: str
    ) -> None:
        _ana, bia, _admin, doc_id, _job = self._setup(api)
        response = api.client.request(method, f"{DOCS}/{doc_id}{suffix}", headers=bia)
        assert response.status_code == 404
        assert response.json()["code"] == "document_not_found"
        # Idêntico a um id que não existe: nada distingue "é de outra pessoa" de "não existe".
        ghost = api.client.request(
            method, f"{DOCS}/00000000-0000-4000-8000-000000000000{suffix}", headers=bia
        )
        assert response.json()["detail"] == ghost.json()["detail"]

    def test_another_users_job_is_a_404(self, api: Api) -> None:
        _ana, bia, _admin, _doc, job_id = self._setup(api)
        assert api.client.get(f"/api/v1/jobs/{job_id}", headers=bia).status_code == 404

    def test_lists_only_show_your_own(self, api: Api) -> None:
        ana, bia, _admin, _doc, _job = self._setup(api)
        assert api.client.get(DOCS, headers=bia).json()["total"] == 0
        assert api.client.get("/api/v1/jobs", headers=bia).json()["total"] == 0
        assert api.client.get(DOCS, headers=ana).json()["total"] == 1

    def test_the_other_users_document_survives_the_attempts(self, api: Api) -> None:
        ana, bia, _admin, doc_id, _job = self._setup(api)
        api.client.delete(f"{DOCS}/{doc_id}", headers=bia)
        api.client.post(f"{DOCS}/{doc_id}/cancel", headers=bia)
        assert api.client.get(f"{DOCS}/{doc_id}", headers=ana).json()["status"] == "queued"
        assert len(api.stored_files()) == 1

    def test_an_admin_can_see_everything(self, api: Api) -> None:
        _ana, _bia, admin, doc_id, job_id = self._setup(api)
        assert api.client.get(f"{DOCS}/{doc_id}", headers=admin).status_code == 200
        assert api.client.get(DOCS, headers=admin).json()["total"] == 1
        assert api.client.get(f"/api/v1/jobs/{job_id}", headers=admin).status_code == 200

    def test_an_api_key_only_reaches_its_owners_documents(self, api: Api) -> None:
        ana, bia, _admin, doc_id, _job = self._setup(api)
        created = api.client.post(
            "/api/v1/api-keys", headers=bia, json={"name": "k", "scopes": ["documents:read"]}
        )
        key = {"X-API-Key": created.json()["key"]}
        assert api.client.get(f"{DOCS}/{doc_id}", headers=key).status_code == 404
        assert api.client.get(DOCS, headers=key).json()["total"] == 0
        assert ana  # a Ana segue com acesso (usado só para montar o cenário)


class TestOriginalDownload:
    def test_returns_exact_bytes_with_defensive_headers(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        content = make_pdf(marker="dl")
        doc_id = api.upload(headers, content, "contrato final.pdf").json()["document"]["id"]
        response = api.client.get(f"{DOCS}/{doc_id}/original", headers=headers)

        assert response.status_code == 200
        assert response.content == content
        assert response.headers["content-type"] == "application/pdf"
        assert response.headers["content-length"] == str(len(content))
        assert response.headers["x-content-type-options"] == "nosniff"
        assert "sandbox" in response.headers["content-security-policy"]
        assert response.headers["cache-control"] == "private, no-store"
        assert response.headers["content-disposition"].startswith("attachment;")

    def test_the_served_type_is_the_detected_one_not_what_the_client_claimed(
        self, api: Api
    ) -> None:
        headers = api.headers_for("ana@example.com")
        # O cliente diz "octet-stream" (genérico, aceito); o conteúdo é PNG.
        doc_id = api.upload(
            headers, make_png(marker="t"), "imagem.png", "application/octet-stream"
        ).json()["document"]["id"]
        response = api.client.get(f"{DOCS}/{doc_id}/original", headers=headers)
        assert response.headers["content-type"] == "image/png"

    @pytest.mark.parametrize(
        "filename",
        [
            'a"b.pdf',
            "a;b.pdf",
            "../../etc/passwd.pdf",
            "..\\..\\win.pdf",
            "x\r\nSet-Cookie: a=b.pdf",
            "relatório ação.pdf",
        ],
    )
    def test_hostile_filenames_cannot_break_the_header_or_escape_the_folder(
        self, api: Api, filename: str
    ) -> None:
        headers = api.headers_for("ana@example.com")
        uploaded = api.upload(headers, make_pdf(marker=filename), filename)
        assert uploaded.status_code == 202, uploaded.text
        doc = uploaded.json()["document"]
        assert "/" not in doc["filename"]
        assert "\\" not in doc["filename"]
        assert "\r" not in doc["filename"]
        assert "\n" not in doc["filename"]

        response = api.client.get(f"{DOCS}/{doc['id']}/original", headers=headers)
        assert response.status_code == 200
        assert "set-cookie" not in response.headers
        disposition = response.headers["content-disposition"]
        assert "\r" not in disposition
        assert "\n" not in disposition
        assert api.stored_files() == {
            f"documents/{doc['id']}/original"
        }  # o nome nunca vira caminho

    def test_a_missing_file_is_a_clean_404(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        doc_id = api.upload(headers, make_pdf(marker="gone")).json()["document"]["id"]
        (api.storage_root / "documents" / doc_id / "original").unlink()
        response = api.client.get(f"{DOCS}/{doc_id}/original", headers=headers)
        assert response.status_code == 404
        assert response.json()["code"] == "original_not_found"


class TestDeleteAndCancel:
    def test_delete_removes_the_file_the_rows_and_allows_a_fresh_upload(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        content = make_pdf(marker="del")
        doc_id = api.upload(headers, content, extra_headers={"Idempotency-Key": "k"}).json()[
            "document"
        ]["id"]

        assert api.client.delete(f"{DOCS}/{doc_id}", headers=headers).status_code == 204
        assert api.stored_files() == set()
        with api.sessions() as session:
            counts = session.execute(
                text(
                    "SELECT (SELECT count(*) FROM documents), (SELECT count(*) FROM jobs),"
                    " (SELECT count(*) FROM idempotency_keys)"
                )
            ).one()
        assert tuple(counts) == (0, 0, 0)
        assert api.client.get(f"{DOCS}/{doc_id}", headers=headers).status_code == 404
        assert api.client.delete(f"{DOCS}/{doc_id}", headers=headers).status_code == 404
        # O mesmo conteúdo volta a ser aceito como novo documento.
        assert api.upload(headers, content).status_code == 202

    def test_cancel_a_queued_job(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        doc_id = api.upload(headers, make_pdf(marker="c")).json()["document"]["id"]
        response = api.client.post(f"{DOCS}/{doc_id}/cancel", headers=headers)
        assert response.status_code == 200
        assert response.json()["status"] == "cancelled"
        assert response.json()["finished_at"] is not None
        assert api.client.get(f"{DOCS}/{doc_id}", headers=headers).json()["status"] == "cancelled"

    def test_cancelling_twice_is_a_conflict(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        doc_id = api.upload(headers, make_pdf(marker="c2")).json()["document"]["id"]
        api.client.post(f"{DOCS}/{doc_id}/cancel", headers=headers)
        again = api.client.post(f"{DOCS}/{doc_id}/cancel", headers=headers)
        assert again.status_code == 409
        assert again.json()["code"] == "job_not_cancellable"

    def test_write_scope_is_needed_to_delete_and_cancel(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        doc_id = api.upload(headers, make_pdf(marker="ro")).json()["document"]["id"]
        created = api.client.post(
            "/api/v1/api-keys", headers=headers, json={"name": "ro", "scopes": ["documents:read"]}
        )
        key = {"X-API-Key": created.json()["key"]}
        assert api.client.delete(f"{DOCS}/{doc_id}", headers=key).status_code == 403
        assert api.client.post(f"{DOCS}/{doc_id}/cancel", headers=key).status_code == 403
        assert api.client.get(f"{DOCS}/{doc_id}", headers=key).status_code == 200


class TestBatch:
    def test_mixed_batch_reports_each_file_independently(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        good, repeated = make_pdf(marker="b1"), make_pdf(marker="b2")
        api.upload(headers, repeated)

        response = _batch(
            api,
            headers,
            [
                ("novo.pdf", good, "application/pdf"),
                ("repetido.pdf", repeated, "application/pdf"),
                ("falso.pdf", b"MZ\x90\x00 isto nao e um pdf", "application/pdf"),
            ],
        )

        assert response.status_code == 202
        body = response.json()
        assert (body["accepted"], body["duplicates"], body["rejected"]) == (1, 1, 1)
        assert [i["outcome"] for i in body["items"]] == ["accepted", "duplicate", "rejected"]
        assert body["items"][2]["error"]["code"] == "unsupported_file_type"
        assert api.queue_length() == 2  # o do upload prévio + o aceito agora

    def test_a_batch_of_only_duplicates_is_200(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        content = make_pdf(marker="bd")
        api.upload(headers, content)
        response = _batch(api, headers, [("a.pdf", content, "application/pdf")])
        assert response.status_code == 200
        assert response.json()["duplicates"] == 1

    def test_a_batch_where_everything_is_rejected_is_422(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        response = _batch(api, headers, [("a.pdf", b"lixo", "application/pdf")])
        assert response.status_code == 422
        assert response.json()["rejected"] == 1
        assert api.stored_files() == set()

    def test_the_file_count_limit_is_enforced(self, make_api) -> None:  # type: ignore[no-untyped-def]
        api = make_api(max_batch_files=2)
        headers = api.headers_for("ana@example.com")
        files = [(f"{i}.pdf", make_pdf(marker=f"m{i}"), "application/pdf") for i in range(3)]
        response = _batch(api, headers, files)
        assert response.status_code == 422
        assert response.json()["code"] == "too_many_files"
        assert api.queue_length() == 0
        assert api.stored_files() == set()
