import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest

from app.modules.extract.parsing import Pypdfium2Engine
from scripts.acquire_study_sample import AcquisitionError, acquire_sample
from tests.extract.test_pdf_engine import make_pdf


def listing(*hashes: str) -> str:
    files = "".join(
        f'<span id="id_sc_field_dc_arquivo_1"><a href="javascript:nm_mostra_doc(\'@SC_par@118@SC_par@grid_transp_arquivos@SC_par@{value}\')">file-{index}.pdf</a></span>'
        f'<a onclick="nm_gp_submit5(\'/blank_abrir_pdf_pastafile/\', \'/grid_transp_publico_diario/\', \'@SC_par@118@SC_par@grid_transp_arquivos@SC_par@{value}\', \'_blank\', \'\', \'440\', \'630\')">PDF</a>'
        for index, value in enumerate(hashes)
    )
    return (
        '<html><body><input name="script_case_init" value="118">'
        '<span id="id_sc_field_seq_1">236</span>'
        '<span id="id_sc_field_ar_referencia_1">14/12/2026</span>'
        f"{files}<div id='sc_grid_toobar_bot'>[1 a 1 de 1]</div>"
        "<span class='sm_counter_total'>1</span></body></html>"
    )


def harness(tmp_path: Path, handler, *, user_agent="TestAgent (+mailto:test@example.invalid)"):
    now = [0.0]
    requests = []

    def clock():
        return now[0]

    def sleeper(delay):
        assert delay >= 0
        now[0] += delay

    def recording_handler(request):
        requests.append((now[0], request))
        return handler(request)

    def client_factory(**kwargs):
        transport = httpx.MockTransport(recording_handler)
        return httpx.Client(transport=transport, **kwargs)

    def run(*, retry_failed=False):
        return acquire_sample(
            root=tmp_path / "study-g1",
            seed=7,
            as_of=date(2026, 12, 15),
            user_agent=user_agent,
            base_url="https://portal.test",
            page_size=500,
            retry_failed=retry_failed,
            http_client_factory=client_factory,
            sleeper=sleeper,
            clock=clock,
        )

    return run, requests


def pdf_response(request, content):
    return httpx.Response(
        200,
        content=content,
        headers={"Content-Type": "application/pdf"},
        request=request,
    )


def test_acquires_real_pdf_with_one_connection_ua_and_two_second_floor(tmp_path):
    portal_hash = "a" * 32
    html = listing(portal_hash)
    pdf = make_pdf(["Real sample content"])

    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404, request=request)
        if request.method == "GET":
            return httpx.Response(
                200,
                content=html,
                headers={"Set-Cookie": "PHPSESSID=test-session"},
                request=request,
            )
        if request.url.path.endswith("/index.php"):
            return httpx.Response(
                200,
                json={"setValue": [{"field": "sc_grid_body", "value": html}]},
                request=request,
            )
        assert portal_hash in parse_qs(request.content.decode())["nmgp_parms"][0]
        return pdf_response(request, pdf)

    run, recorded = harness(tmp_path, handler)
    result = run()

    assert result["status"] == "complete"
    assert result["selected_issue_count"] == 1
    assert result["acquired_issue_count"] == 1
    assert result["stored_pdf_count"] == 1
    assert result["policy_check"]["robots"]["http_status"] == 404
    assert result["policy_check"]["robots"]["grid_allowed"] is None
    assert all(request.headers["user-agent"] == "TestAgent (+mailto:test@example.invalid)" for _, request in recorded)
    assert all(second[0] - first[0] >= 2 for first, second in zip(recorded, recorded[1:]))

    file_state = result["issues"][0]["files"][0]
    blob = tmp_path / "study-g1" / "blobs" / Path(*Path(file_state["storage_uri"]).parts[1:])
    assert blob.is_file()
    assert file_state["sha256"] == __import__("hashlib").sha256(pdf).hexdigest()
    with Pypdfium2Engine(blob.read_bytes()) as engine:
        assert engine.page_count == 1
        assert "Real sample content" in engine.page_text(0)
    assert (tmp_path / "study-g1" / "study-report.md").is_file()


def test_resume_keeps_prior_blob_and_retries_only_missing_attachment(tmp_path):
    first_hash, second_hash = "a" * 32, "b" * 32
    html = listing(first_hash, second_hash)
    first_pdf = make_pdf(["First attachment"])
    second_pdf = make_pdf(["Second attachment"])
    fail_second = [True]
    downloads = []

    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404, request=request)
        if request.method == "GET":
            return httpx.Response(200, content=html, headers={"Set-Cookie": "PHPSESSID=s"}, request=request)
        if request.url.path.endswith("/index.php"):
            return httpx.Response(200, json={"setValue": [{"field": "sc_grid_body", "value": html}]}, request=request)
        portal_hash = parse_qs(request.content.decode())["nmgp_parms"][0][-32:]
        downloads.append(portal_hash)
        if portal_hash == second_hash and fail_second[0]:
            return httpx.Response(200, content="invalid remote body with personal data", headers={"Content-Type": "text/html"}, request=request)
        return pdf_response(request, first_pdf if portal_hash == first_hash else second_pdf)

    run, _ = harness(tmp_path, handler)
    first_result = run()
    assert first_result["status"] == "partial_final"
    assert first_result["stored_pdf_count"] == 1
    first_state = first_result["issues"][0]["files"][0]
    existing_blob = (
        tmp_path / "study-g1" / "blobs" / Path(*Path(first_state["storage_uri"]).parts[1:])
    )
    original = existing_blob.read_bytes()
    original_mtime = existing_blob.stat().st_mtime_ns
    assert "invalid remote body" not in json.dumps(first_result)

    fail_second[0] = False
    downloads.clear()
    second_result = run(retry_failed=True)

    assert second_result["status"] == "complete"
    assert second_result["acquired_issue_count"] == 1
    assert second_result["stored_pdf_count"] == 2
    assert downloads == [second_hash]
    assert existing_blob.read_bytes() == original
    assert existing_blob.stat().st_mtime_ns == original_mtime


def test_robots_403_records_block_and_does_not_request_grid(tmp_path):
    def handler(request):
        assert request.url.path == "/robots.txt"
        return httpx.Response(403, headers={"Retry-After": "17"}, request=request)

    run, requests = harness(tmp_path, handler)
    result = run()

    assert result["status"] == "blocked"
    assert result["policy_check"]["robots"]["http_status"] == 403
    assert result["policy_check"]["robots"]["retry_after_seconds"] == 17
    assert len(requests) == 1


def test_robots_explicit_disallow_is_recorded_and_stops(tmp_path):
    def handler(request):
        assert request.url.path == "/robots.txt"
        return httpx.Response(200, content="User-agent: *\nDisallow: /blank_abrir_pdf_pastafile/\n", request=request)

    run, requests = harness(tmp_path, handler)
    result = run()

    robots = result["policy_check"]["robots"]
    assert result["status"] == "blocked"
    assert robots["grid_allowed"] is True
    assert robots["download_allowed"] is False
    assert robots["rules_sha256"]
    assert len(requests) == 1


def test_listing_without_explicit_total_stops_without_downloading_or_guessing_end(tmp_path):
    portal_hash = "a" * 32
    html = listing(portal_hash).replace("<span class='sm_counter_total'>1</span>", "")

    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404, request=request)
        if request.method == "GET":
            return httpx.Response(200, content=html, headers={"Set-Cookie": "PHPSESSID=s"}, request=request)
        if request.url.path.endswith("/index.php"):
            return httpx.Response(200, json={"setValue": [{"field": "sc_grid_body", "value": html}]}, request=request)
        raise AssertionError("a file download must not start when the listing total is unknown")

    run, requests = harness(tmp_path, handler)
    result = run()

    assert result["status"] == "failed"
    assert result["selected_issue_count"] == 0
    assert len(requests) == 2
    assert result["failures"][-1]["error"] == "HTML inicial deve conter exatamente um span.sm_counter_total"
    report = (tmp_path / "study-g1" / "study-report.md").read_text(encoding="utf-8")
    assert "HTML inicial deve conter exatamente um span.sm_counter_total" in report
    assert "Listagem do portal: total não determinado; seleção não iniciada." in report
    assert "termos: unverified; no explicit prohibition documented" in report


def test_real_portal_rejects_missing_contact_before_opening_http_client(tmp_path):
    client_calls = []

    def client_factory(**kwargs):
        client_calls.append(kwargs)
        raise AssertionError("no HTTP client should be created")

    with pytest.raises(AcquisitionError, match="contato explícito"):
        acquire_sample(
            root=tmp_path / "study-g1",
            user_agent="ArgosBot/0.1",
            http_client_factory=client_factory,
        )
    assert client_calls == []


def test_persistent_http_failure_is_final_and_reports_exact_status_without_repeating(tmp_path):
    portal_hash = "d" * 32
    html = listing(portal_hash)
    downloads = []

    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404, request=request)
        if request.method == "GET":
            return httpx.Response(200, content=html, headers={"Set-Cookie": "PHPSESSID=s"}, request=request)
        if request.url.path.endswith("/index.php"):
            return httpx.Response(200, json={"setValue": [{"field": "sc_grid_body", "value": html}]}, request=request)
        downloads.append(request)
        return httpx.Response(502, content="remote personal data must not be logged", request=request)

    run, requests = harness(tmp_path, handler)
    first_result = run()

    assert first_result["status"] == "paused_circuit_open"
    assert first_result["stored_pdf_count"] == 0
    file_state = first_result["issues"][0]["files"][0]
    assert file_state["status"] == "failed_final"
    failure = next(f for f in reversed(first_result["failures"]) if f["stage"] == "download_or_bronze_validation")
    assert failure["http_status"] == 502
    assert failure["attempts"] == 5
    assert failure["final"] is True
    assert "remote personal data" not in json.dumps(first_result)
    assert len(downloads) == 5

    count_before_cooldown_check = len(requests)
    early_resume = run()
    assert early_resume["status"] == "paused_circuit_open"
    assert len(requests) == count_before_cooldown_check

    manifest_path = tmp_path / "study-g1" / "manifest.json"
    saved = json.loads(manifest_path.read_text(encoding="utf-8"))
    saved["circuit_retry_after"] = (
        datetime.now(timezone.utc) - timedelta(seconds=1)
    ).isoformat()
    manifest_path.write_text(json.dumps(saved), encoding="utf-8")

    settled = run()
    assert settled["status"] == "partial_final"
    assert settled["issues"][0]["files"][0]["status"] == "failed_final"
    assert len(downloads) == 5
