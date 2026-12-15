"""Testes offline do PATCH PROPOSTO (acquire_study_sample_proposta.py). Sem rede: transporte falso.

Usa somente diretórios temporários; não lê nem escreve data/study-g1.
"""

import hashlib
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs

import httpx

from acquire_study_sample_proposta import acquire_sample
from app.modules.collector import portal as portal_module
from tests.extract.test_pdf_engine import make_pdf

HERE = Path(__file__).resolve().parent
PORTAL_HASH = "e" * 32


def listing(*hashes: str) -> str:
    files = "".join(
        f'<span id="id_sc_field_dc_arquivo_1"><a href="javascript:nm_mostra_doc(\'@SC_par@118@SC_par@grid_transp_arquivos@SC_par@{value}\')">file-{index}.pdf</a></span>'
        f"<a onclick=\"nm_gp_submit5('/blank_abrir_pdf_pastafile/', '/grid_transp_publico_diario/', '@SC_par@118@SC_par@grid_transp_arquivos@SC_par@{value}', '_blank', '', '440', '630')\">PDF</a>"
        for index, value in enumerate(hashes)
    )
    return (
        '<html><body><input name="script_case_init" value="118">'
        '<span id="id_sc_field_seq_1">236</span>'
        '<span id="id_sc_field_ar_referencia_1">14/12/2026</span>'
        f"{files}<div id='sc_grid_toobar_bot'>[1 a 1 de 1]</div>"
        "<span class='sm_counter_total'>1</span></body></html>"
    )


def harness(tmp_path: Path, handler):
    now = [0.0]
    downloads = []

    def clock():
        return now[0]

    def sleeper(delay):
        now[0] += delay

    def recording(request):
        if request.url.path == "/blank_abrir_pdf_pastafile/":
            downloads.append(parse_qs(request.content.decode())["nmgp_parms"][0])
        return handler(request)

    def client_factory(**kwargs):
        return httpx.Client(transport=httpx.MockTransport(recording), **kwargs)

    def run():
        return acquire_sample(
            root=tmp_path / "study-g1",
            seed=7,
            as_of=date(2026, 12, 15),
            user_agent="TestAgent (+mailto:test@example.invalid)",
            base_url="https://portal.test",
            page_size=500,
            http_client_factory=client_factory,
            sleeper=sleeper,
            clock=clock,
        )

    return run, downloads


def base_handler(html, download):
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404, request=request)
        if request.method == "GET":
            return httpx.Response(
                200, content=html, headers={"Set-Cookie": "PHPSESSID=s"}, request=request
            )
        if request.url.path.endswith("/index.php"):
            return httpx.Response(
                200, json={"setValue": [{"field": "sc_grid_body", "value": html}]}, request=request
            )
        return download(request)

    return handler


def expire_cooldown(tmp_path: Path):
    path = tmp_path / "study-g1" / "manifest.json"
    saved = json.loads(path.read_text(encoding="utf-8"))
    saved["circuit_retry_after"] = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    path.write_text(json.dumps(saved), encoding="utf-8")


def test_500_final_is_recorded_with_status_and_evidence_is_kept(tmp_path):
    html = listing(PORTAL_HASH)
    run, downloads = harness(tmp_path, base_handler(html, lambda r: httpx.Response(500, request=r)))
    first = run()
    assert first["status"] == "paused_circuit_open"
    file_state = first["issues"][0]["files"][0]
    assert file_state["status"] == "failed_final"
    failure = next(
        f for f in reversed(first["failures"]) if f["stage"] == "download_or_bronze_validation"
    )
    assert failure["http_status"] == 500 and failure["attempts"] == 5 and failure["final"] is True
    assert len(downloads) == 5

    expire_cooldown(tmp_path)
    settled = run()
    # failed_final não é repetido sem --retry-failed; o registro anterior permanece.
    assert len(downloads) == 5
    assert settled["failures"][: len(first["failures"])] == first["failures"]
    assert settled["issues"][0]["files"][0]["status"] == "failed_final"


def test_generic_failure_is_retried_once_then_final_not_forever(tmp_path):
    html = listing(PORTAL_HASH)

    def boom(request):
        raise RuntimeError("falha inesperada")

    run, downloads = harness(tmp_path, base_handler(html, boom))
    first = run()
    file_state = first["issues"][0]["files"][0]
    assert file_state["status"] == "failed"
    assert file_state["failed_runs"] == 1
    assert first["issues"][0]["status"] == "partial"
    assert len(downloads) == 1

    second = run()
    file_state = second["issues"][0]["files"][0]
    assert file_state["status"] == "failed_final"
    assert file_state["failed_runs"] == 2
    assert len(downloads) == 2

    third = run()
    # Orçamento esgotado: a terceira execução não baixa mais este arquivo.
    assert len(downloads) == 2
    assert third["issues"][0]["files"][0]["status"] == "failed_final"


def test_all_files_stored_marks_issue_stored_and_records_provenance(tmp_path):
    html = listing(PORTAL_HASH)
    pdf = make_pdf(["conteudo"])
    run, _ = harness(
        tmp_path,
        base_handler(
            html,
            lambda r: httpx.Response(
                200, content=pdf, headers={"Content-Type": "application/pdf"}, request=r
            ),
        ),
    )
    result = run()
    assert result["status"] == "complete"
    assert result["issues"][0]["status"] == "stored"

    run_record = result["runs"][-1]
    script_sha = hashlib.sha256(
        (HERE / "acquire_study_sample_proposta.py").read_bytes()
    ).hexdigest()
    portal_sha = hashlib.sha256(Path(portal_module.__file__).read_bytes()).hexdigest()
    assert run_record["acquire_script_sha256"] == script_sha
    assert run_record["portal_module_sha256"] == portal_sha
    assert run_record["page_size"] == 500
