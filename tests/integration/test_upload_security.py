"""Uploads hostis: o que entra no sistema, e a garantia de que o que é recusado não deixa rastro."""

import hashlib
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import text

from tests.factories import (
    make_encrypted_pdf,
    make_jpeg,
    make_pdf,
    make_png,
    make_png_bomb,
    make_tiff,
)
from tests.integration.conftest import Api

DOCS = "/api/v1/documents"


def assert_nothing_left_behind(api: Api) -> None:
    """Uma recusa não pode deixar arquivo, linha no banco, job na fila nem rascunho em disco."""
    assert api.stored_files() == set(), "arquivo publicado apesar da recusa"
    staging = api.storage_root / ".incoming"
    leftovers = [p.name for p in staging.rglob("*") if p.is_file()] if staging.exists() else []
    assert leftovers == [], f"rascunhos esquecidos em .incoming: {leftovers}"
    with api.sessions() as session:
        rows = session.execute(
            text("SELECT (SELECT count(*) FROM documents), (SELECT count(*) FROM jobs)")
        ).one()
    assert tuple(rows) == (0, 0)
    assert api.queue_length() == 0


class TestDisguisedAndUnsupportedFiles:
    @pytest.mark.parametrize(
        ("content", "filename", "declared"),
        [
            (b"MZ\x90\x00\x03\x00\x00\x00 executavel", "documento.pdf", "application/pdf"),
            (b"PK\x03\x04 zip", "documento.pdf", "application/pdf"),
            (b"<html><script>alert(1)</script></html>", "pagina.pdf", "application/pdf"),
            (b'<svg xmlns="http://www.w3.org/2000/svg"><script/></svg>', "x.png", "image/png"),
            (b"GIF89a\x01\x00\x01\x00", "x.png", "image/png"),
            (b"RIFF\x00\x00\x00\x00WEBPVP8 ", "x.jpg", "image/jpeg"),
            (b"BM\x00\x00\x00\x00", "x.png", "image/png"),
            (b"#!/bin/sh\nrm -rf /\n", "script.pdf", "application/pdf"),
            (b"texto simples, sem assinatura", "nota.txt", "text/plain"),
            (b" %PDF-1.4 espaco antes da assinatura", "a.pdf", "application/pdf"),
            (b"II+\x00\x08\x00\x00\x00 bigtiff", "a.tiff", "image/tiff"),
        ],
        ids=[
            "exe",
            "zip",
            "html",
            "svg",
            "gif",
            "webp",
            "bmp",
            "shell",
            "text",
            "leading-space",
            "bigtiff",
        ],
    )
    def test_content_without_a_supported_signature_is_415(
        self, api: Api, content: bytes, filename: str, declared: str
    ) -> None:
        headers = api.headers_for("ana@example.com")
        response = api.upload(headers, content, filename, declared)
        assert response.status_code == 415, response.text
        assert response.json()["code"] == "unsupported_file_type"
        assert_nothing_left_behind(api)

    def test_a_png_declared_as_pdf_is_rejected(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        response = api.upload(headers, make_png(marker="m"), "x.png", "application/pdf")
        assert response.status_code == 415
        assert response.json()["code"] == "content_type_mismatch"
        assert_nothing_left_behind(api)

    @pytest.mark.parametrize(
        "filename", ["foto.png", "doc.exe", "doc.pdf.exe", "doc.html", "doc.svg"]
    )
    def test_a_pdf_with_a_misleading_extension_is_rejected(self, api: Api, filename: str) -> None:
        headers = api.headers_for("ana@example.com")
        response = api.upload(headers, make_pdf(marker=filename), filename)
        assert response.status_code == 415
        assert response.json()["code"] == "extension_mismatch"
        assert_nothing_left_behind(api)

    @pytest.mark.parametrize(
        ("filename", "declared"),
        [
            ("semextensao", "application/octet-stream"),
            ("doc.PDF", "application/pdf; charset=binary"),
            ("a.pdf", ""),
        ],
    )
    def test_legitimate_variations_are_accepted(
        self, api: Api, filename: str, declared: str
    ) -> None:
        headers = api.headers_for("ana@example.com")
        response = api.upload(headers, make_pdf(marker=filename), filename, declared)
        assert response.status_code == 202, response.text

    def test_an_empty_file_is_422(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        response = api.upload(headers, b"", "vazio.pdf")
        assert response.status_code == 422
        assert response.json()["code"] == "empty_file"
        assert_nothing_left_behind(api)

    def test_the_declared_content_type_never_overrides_the_detected_type(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        response = api.upload(headers, make_jpeg(marker="j"), "foto", "application/octet-stream")
        assert response.status_code == 202
        assert response.json()["document"]["kind"] == "jpeg"


class TestSizeLimits:
    def test_a_file_over_the_limit_is_413_and_leaves_nothing(self, make_api) -> None:  # type: ignore[no-untyped-def]
        api = make_api(max_upload_bytes=2048)
        headers = api.headers_for("ana@example.com")
        response = api.upload(headers, make_pdf(marker="x" * 5000))
        assert response.status_code == 413
        assert response.json()["code"] == "file_too_large"
        assert_nothing_left_behind(api)

    def test_a_file_exactly_at_the_limit_is_accepted(self, make_api) -> None:  # type: ignore[no-untyped-def]
        api = make_api(max_upload_bytes=2048)
        headers = api.headers_for("ana@example.com")
        fill = 2048 - len(make_pdf(marker=""))
        padded = make_pdf(marker="y" * fill)
        while len(padded) != 2048:  # o número em `startxref` ganha dígitos: reajusta até fechar
            fill -= len(padded) - 2048
            padded = make_pdf(marker="y" * fill)
        assert len(padded) == 2048
        assert api.upload(headers, padded).status_code == 202
        assert api.upload(headers, padded + b"\n").status_code == 413

    def test_an_oversized_request_is_refused_before_it_is_parsed_or_stored(self, make_api) -> None:  # type: ignore[no-untyped-def]
        api = make_api(max_upload_bytes=1024, max_batch_files=1)  # teto do corpo: 1 KiB + 1 MiB
        headers = api.headers_for("ana@example.com")
        response = api.upload(headers, b"%PDF-1.4\n" + b"0" * (3 * 1024 * 1024))
        assert response.status_code == 413
        assert response.json()["code"] == "request_too_large"
        assert_nothing_left_behind(api)

    def test_a_chunked_body_without_content_length_is_still_capped(self, make_api) -> None:  # type: ignore[no-untyped-def]
        """O cliente pode mentir ou omitir o Content-Length: o limite conta os bytes recebidos."""
        api = make_api(max_upload_bytes=1024, max_batch_files=1)
        headers = api.headers_for("ana@example.com")
        boundary = "limite123"

        def body() -> Iterator[bytes]:
            yield (
                f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="a.pdf"\r\n'
                "Content-Type: application/pdf\r\n\r\n%PDF-1.4\n"
            ).encode()
            for _ in range(40):  # 40 x 64 KiB = 2,5 MiB, sem Content-Length
                yield b"0" * 65536
            yield f"\r\n--{boundary}--\r\n".encode()

        response = api.client.post(
            DOCS,
            headers={**headers, "Content-Type": f"multipart/form-data; boundary={boundary}"},
            content=body(),
        )
        assert response.status_code == 413, response.text
        assert_nothing_left_behind(api)

    def test_anonymous_uploads_are_refused_before_the_body_is_read(self, make_api) -> None:  # type: ignore[no-untyped-def]
        """Sem isso, qualquer um faria o servidor gravar o corpo em disco só para levar 401."""
        api = make_api(max_upload_bytes=1024, max_batch_files=1)
        response = api.upload({}, b"%PDF-1.4\n" + b"0" * (3 * 1024 * 1024))
        assert response.status_code == 401  # e não 413: nem chegou a medir o corpo
        assert response.json()["code"] == "authentication_required"
        assert response.headers["www-authenticate"] == "Bearer"
        assert_nothing_left_behind(api)

    def test_a_chunked_json_body_is_capped_too(self, api: Api) -> None:
        def chunks() -> Iterator[bytes]:
            yield b'{"email":"a@b.co","password":"'
            for _ in range(40):
                yield b"x" * 65536
            yield b'"}'

        response = api.client.post(
            "/api/v1/auth/login", content=chunks(), headers={"Content-Type": "application/json"}
        )
        assert response.status_code == 413, response.text
        assert response.json()["code"] == "request_too_large"

    def test_json_endpoints_have_a_small_body_cap_too(self, api: Api) -> None:
        response = api.client.post(
            "/api/v1/auth/login",
            content=b'{"email":"a@b.co","password":"' + b"x" * (2 * 1024 * 1024) + b'"}',
            headers={"Content-Type": "application/json"},
        )
        assert response.status_code == 413
        assert response.json()["code"] == "request_too_large"


class TestInspectionLimits:
    def test_too_many_pages(self, make_api) -> None:  # type: ignore[no-untyped-def]
        api = make_api(max_pdf_pages=3)
        headers = api.headers_for("ana@example.com")
        assert api.upload(headers, make_pdf(pages=3, marker="ok")).status_code == 202
        response = api.upload(headers, make_pdf(pages=4, marker="many"))
        assert response.status_code == 422
        assert response.json()["code"] == "too_many_pages"

    def test_a_tiff_with_too_many_frames_counts_as_too_many_pages(self, make_api) -> None:  # type: ignore[no-untyped-def]
        api = make_api(max_pdf_pages=3)
        headers = api.headers_for("ana@example.com")
        response = api.upload(headers, make_tiff(frames=5, marker="f"), "x.tiff", "image/tiff")
        assert response.status_code == 422
        assert response.json()["code"] == "too_many_pages"
        assert_nothing_left_behind(api)

    def test_the_pixel_budget_depends_on_the_requested_dpi(self, api: Api) -> None:
        """5000 x 5000 pt: 25 Mpx a 72 dpi (ok), 1,7 Gpx a 600 dpi (recusado)."""
        headers = api.headers_for("ana@example.com")
        content = make_pdf(width=5000, height=5000, marker="dpi")
        low = api.upload(headers, content, dpi=72)
        assert low.status_code == 202, low.text

        other = make_pdf(width=5000, height=5000, marker="dpi2")
        high = api.upload(headers, other, dpi=600)
        assert high.status_code == 422
        assert high.json()["code"] == "page_too_large"

    def test_an_absurdly_large_page_is_refused(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        response = api.upload(
            headers, make_pdf(width=200_000, height=200_000, marker="huge"), dpi=72
        )
        assert response.status_code == 422
        assert response.json()["code"] in {"page_too_large", "invalid_file"}
        assert_nothing_left_behind(api)

    def test_a_decompression_bomb_is_refused_without_harming_the_api(self, api: Api) -> None:
        """Poucos KB em disco, 144 milhões de pixels abertos. A API segue de pé depois."""
        headers = api.headers_for("ana@example.com")
        bomb = make_png_bomb(12000, 12000)
        assert len(bomb) < 1024 * 1024

        response = api.upload(headers, bomb, "bomba.png", "image/png")
        assert response.status_code == 422, response.text
        assert response.json()["code"] in {"page_too_large", "resource_limit", "invalid_file"}
        assert_nothing_left_behind(api)
        assert api.client.get("/api/v1/health").status_code == 200
        assert (
            api.upload(headers, make_png(marker="depois"), "ok.png", "image/png").status_code == 202
        )

    def test_an_encrypted_pdf_is_refused(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        response = api.upload(headers, make_encrypted_pdf())
        assert response.status_code == 422
        assert response.json()["code"] == "encrypted_pdf"
        assert_nothing_left_behind(api)

    @pytest.mark.parametrize(
        ("content", "filename", "ctype"),
        [
            (b"%PDF-1.4\nisto nao e um pdf de verdade\n", "x.pdf", "application/pdf"),
            (make_png(marker="t")[:40], "x.png", "image/png"),
            (make_jpeg(marker="t")[:50], "x.jpg", "image/jpeg"),
            (make_tiff(marker="t")[:30], "x.tiff", "image/tiff"),
            (make_pdf(marker="cut")[:120], "x.pdf", "application/pdf"),
        ],
        ids=["fake-pdf", "truncated-png", "truncated-jpeg", "truncated-tiff", "truncated-pdf"],
    )
    def test_corrupt_or_truncated_files_are_422_not_500(
        self, api: Api, content: bytes, filename: str, ctype: str
    ) -> None:
        headers = api.headers_for("ana@example.com")
        response = api.upload(headers, content, filename, ctype)
        assert response.status_code == 422, response.text
        assert response.json()["code"] in {"invalid_file", "inspection_failed"}
        assert_nothing_left_behind(api)


class TestConcurrency:
    def test_identical_uploads_racing_each_other_create_exactly_one_document(
        self, api: Api
    ) -> None:
        headers = api.headers_for("ana@example.com")
        content = make_pdf(marker="race")

        def send(_: int) -> tuple[int, str]:
            response = api.upload(headers, content)
            assert response.status_code in {200, 202}, response.text
            return response.status_code, response.json()["document"]["id"]

        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(send, range(6)))

        assert len({doc_id for _, doc_id in results}) == 1
        assert [status for status, _ in results].count(202) == 1
        assert api.queue_length() == 1
        assert len(api.stored_files()) == 1
        with api.sessions() as session:
            assert session.execute(text("SELECT count(*) FROM documents")).scalar_one() == 1

    def test_concurrent_distinct_uploads_all_succeed_independently(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        contents = [make_pdf(marker=f"d{i}") for i in range(6)]
        with ThreadPoolExecutor(max_workers=6) as pool:
            statuses = list(pool.map(lambda c: api.upload(headers, c).status_code, contents))
        assert statuses == [202] * 6
        assert api.queue_length() == 6
        assert len(api.stored_files()) == 6

    def test_the_stored_bytes_always_match_the_recorded_hash(self, api: Api) -> None:
        headers = api.headers_for("ana@example.com")
        for i in range(3):
            doc = api.upload(headers, make_pdf(pages=i + 1, marker=f"h{i}")).json()["document"]
            stored = (api.storage_root / "documents" / doc["id"] / "original").read_bytes()
            assert hashlib.sha256(stored).hexdigest() == doc["sha256"]
            assert len(stored) == doc["size_bytes"]
            uuid.UUID(doc["id"])  # id gerado pelo servidor, nunca derivado de entrada do cliente


class TestUploadRateLimit:
    def test_uploads_are_throttled_per_user_with_standard_headers(self, make_api) -> None:  # type: ignore[no-untyped-def]
        api = make_api(rate_limit_enabled=True, rate_limit_upload_per_minute=2)
        ana, bia = api.headers_for("ana@example.com"), api.headers_for("bia@example.com")

        first = api.upload(ana, make_pdf(marker="r1"))
        assert first.status_code == 202
        assert first.headers["x-ratelimit-limit"] == "2"
        assert first.headers["x-ratelimit-remaining"] == "1"
        assert api.upload(ana, make_pdf(marker="r2")).status_code == 202

        blocked = api.upload(ana, make_pdf(marker="r3"))
        assert blocked.status_code == 429
        assert blocked.json()["code"] == "rate_limited"
        assert int(blocked.headers["retry-after"]) >= 1
        assert blocked.headers["x-ratelimit-remaining"] == "0"
        assert api.queue_length() == 2  # o terceiro não foi aceito

        assert api.upload(bia, make_pdf(marker="r4")).status_code == 202  # cota por usuário

    def test_general_requests_have_their_own_limit(self, make_api) -> None:  # type: ignore[no-untyped-def]
        api = make_api(rate_limit_enabled=True, rate_limit_default_per_minute=3)
        headers = api.headers_for("ana@example.com")
        statuses = [api.client.get(DOCS, headers=headers).status_code for _ in range(5)]
        assert statuses == [200, 200, 200, 429, 429]

    def test_each_api_key_has_its_own_quota(self, make_api) -> None:  # type: ignore[no-untyped-def]
        api = make_api(rate_limit_enabled=True, rate_limit_default_per_minute=4)
        headers = api.headers_for("ana@example.com")
        keys = []
        for name in ("a", "b"):
            created = api.client.post(
                "/api/v1/api-keys",
                headers=headers,
                json={"name": name, "scopes": ["documents:read"]},
            )
            keys.append({"X-API-Key": created.json()["key"]})
        for _ in range(4):
            api.client.get(DOCS, headers=keys[0])
        assert api.client.get(DOCS, headers=keys[0]).status_code == 429
        assert api.client.get(DOCS, headers=keys[1]).status_code == 200
