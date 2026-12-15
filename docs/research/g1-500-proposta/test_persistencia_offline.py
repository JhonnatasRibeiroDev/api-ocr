"""Testes offline do contrato de bloqueio persistente (PortalRateLimited.persistent) — PATCH PROPOSTO.

Cobre: inf, valor gigantesco, Retry-After finito exato, limite de 100 anos, 403/429, robots,
listagem, manifesto retomado, liberação explícita e evidência sem corpo de resposta.
Nenhuma requisição real: transporte falso e relógio falso. Só escreve em tmp_path.
"""

import json
from datetime import datetime, timedelta
from pathlib import Path

import httpx
import pytest

import acquire_study_sample_proposta as proposta
from app.modules.collector.portal import MAX_FINITE_BLOCK_SECONDS, PortalRateLimited
from classificacao_falhas import classify_download_error
from harness_persistencia import (
    PORTAL_HASH,
    expire_cooldown,
    listing,
    load_manifest,
    manifest_path,
    portal_handler,
    run_factory,
    utc_now,
    write_manifest,
)

HTML = listing(PORTAL_HASH)
HUNDRED_YEARS = float(MAX_FINITE_BLOCK_SECONDS)
BODY_SECRET = "remote personal data must not be logged"


def fresh_manifest() -> dict:
    return {"failures": [], "issues": []}


def strict_json(path: Path) -> dict:
    """Lê o manifesto rejeitando Infinity/NaN, que JSON estrito não aceita."""

    def reject(value):
        raise ValueError(f"constante não permitida em JSON: {value}")

    return json.loads(path.read_text(encoding="utf-8"), parse_constant=reject)


# ---------- unidade: decisão finito x persistente ----------


@pytest.mark.parametrize("requested", [float("inf"), 1e20, 1e300, float("nan"), HUNDRED_YEARS + 1])
def test_nao_representavel_vira_persistente_sem_prazo(requested):
    manifest = fresh_manifest()
    persistent = proposta._block_from_retry(manifest, requested, http_status=429, stage="download")
    assert persistent is True
    assert manifest["status"] == "blocked_persistent"
    assert manifest["circuit_persistent"] is True
    assert manifest["circuit_retry_after"] is None
    assert manifest["circuit_cooldown_seconds"] is None
    assert manifest["blocks"][-1]["persistent"] is True


def test_limite_exato_de_100_anos_continua_finito_e_exato():
    manifest = fresh_manifest()
    persistent = proposta._block_from_retry(
        manifest, HUNDRED_YEARS, http_status=429, stage="download"
    )
    assert persistent is False
    opened = datetime.fromisoformat(manifest["circuit_opened_at"])
    deadline = datetime.fromisoformat(manifest["circuit_retry_after"])
    assert deadline - opened == timedelta(seconds=HUNDRED_YEARS)


def test_retry_after_finito_mantem_prazo_real_sem_arredondar_para_cima():
    manifest = fresh_manifest()
    persistent = proposta._block_from_retry(manifest, 3600.0, http_status=429, stage="download")
    assert persistent is False
    assert manifest["status"] == "blocked"
    assert manifest["circuit_persistent"] is False
    opened = datetime.fromisoformat(manifest["circuit_opened_at"])
    deadline = datetime.fromisoformat(manifest["circuit_retry_after"])
    assert deadline - opened == timedelta(seconds=3600)
    entry = manifest["blocks"][-1]
    assert entry["retry_after_seconds"] == 3600.0 and entry["persistent"] is False


def test_sem_retry_after_usa_padrao_finito_de_900_segundos():
    manifest = fresh_manifest()
    assert proposta._block_from_retry(manifest, None, http_status=429, stage="listing") is False
    opened = datetime.fromisoformat(manifest["circuit_opened_at"])
    assert datetime.fromisoformat(manifest["circuit_retry_after"]) - opened == timedelta(
        seconds=900
    )


@pytest.mark.parametrize("bad", [float("inf"), 1e20, float("nan")])
def test_set_circuit_cooldown_recusa_duracao_nao_representavel_sem_overflow(bad):
    # Guarda de defesa: ValueError explícito, nunca OverflowError do timedelta.
    with pytest.raises(ValueError):
        proposta._set_circuit_cooldown(fresh_manifest(), bad)


def test_classificador_persistente_nao_tem_prazo_e_finito_mantem_exato():
    persistent = classify_download_error(
        PortalRateLimited(429, HUNDRED_YEARS, requested_retry_after=float("inf"), persistent=True)
    )
    assert persistent.persistent is True
    assert persistent.cooldown_seconds is None
    assert persistent.file_status == "blocked" and persistent.stop_run is True

    finite = classify_download_error(PortalRateLimited(403, 3600.0, requested_retry_after=3600.0))
    assert finite.persistent is False
    assert finite.cooldown_seconds == 3600.0 and finite.file_status == "blocked"


def test_classificador_marca_persistente_mesmo_sem_flag_quando_pedido_nao_representavel():
    exc = PortalRateLimited(429, HUNDRED_YEARS, requested_retry_after=1e20, persistent=False)
    assert classify_download_error(exc).persistent is True


# ---------- integração com transporte falso ----------


def test_download_429_inf_persiste_bloqueio_e_retomada_nao_toca_o_portal(tmp_path):
    def download(request):
        if request.url.path == "/blank_abrir_pdf_pastafile/":
            return httpx.Response(
                429, headers={"Retry-After": "inf"}, content=BODY_SECRET, request=request
            )
        return httpx.Response(500, request=request)

    run, traffic = run_factory(proposta, tmp_path, portal_handler(HTML, download=download))
    first = run()
    assert first["status"] == "blocked_persistent"
    assert first["issues"][0]["files"][0]["status"] == "blocked"
    persisted = strict_json(manifest_path(tmp_path))  # sem Infinity no arquivo
    assert persisted["circuit_retry_after"] is None
    assert persisted["circuit_persistent"] is True

    before = len(traffic)
    resumed = run()
    assert resumed["status"] == "blocked_persistent"
    assert len(traffic) == before
    # Mesmo após um prazo de expiração inventado no manifesto, continua sem tráfego.
    saved = load_manifest(tmp_path)
    saved["circuit_retry_after"] = (utc_now() - timedelta(days=3650)).isoformat()
    write_manifest(tmp_path, saved)
    assert run()["status"] == "blocked_persistent"
    assert len(traffic) == before


def test_download_403_gigante_tambem_e_persistente(tmp_path):
    def download(request):
        if request.url.path == "/blank_abrir_pdf_pastafile/":
            return httpx.Response(403, headers={"Retry-After": "1e20"}, request=request)
        return httpx.Response(500, request=request)

    run, traffic = run_factory(proposta, tmp_path, portal_handler(HTML, download=download))
    first = run()
    assert first["status"] == "blocked_persistent"
    assert load_manifest(tmp_path)["circuit_retry_after"] is None
    before = len(traffic)
    assert run()["status"] == "blocked_persistent"
    assert len(traffic) == before


def test_download_429_finito_retoma_so_depois_do_prazo(tmp_path):
    def download(request):
        if request.url.path == "/blank_abrir_pdf_pastafile/":
            return httpx.Response(429, headers={"Retry-After": "3600"}, request=request)
        return httpx.Response(500, request=request)

    run, traffic = run_factory(proposta, tmp_path, portal_handler(HTML, download=download))
    first = run()
    assert first["status"] == "blocked"
    saved = load_manifest(tmp_path)
    opened = datetime.fromisoformat(saved["circuit_opened_at"])
    assert datetime.fromisoformat(saved["circuit_retry_after"]) - opened == timedelta(seconds=3600)

    before = len(traffic)
    assert run()["status"] in {"blocked", "paused_circuit_open"}
    assert len(traffic) == before  # antes do prazo: nenhum tráfego

    expire_cooldown(tmp_path)
    run()
    assert len(traffic) > before  # depois do prazo: a execução volta a consultar o portal


def test_robots_inf_nao_levanta_e_grava_bloqueio_persistente(tmp_path):
    def robots(request):
        return httpx.Response(429, headers={"Retry-After": "inf"}, request=request)

    run, traffic = run_factory(proposta, tmp_path, portal_handler(HTML, robots=robots))
    result = run()  # antes: OverflowError sem gravar o manifesto
    assert result["status"] == "blocked_persistent"
    assert result["policy_check"]["robots"]["http_status"] == 429
    strict_json(manifest_path(tmp_path))
    before = len(traffic)
    assert run()["status"] == "blocked_persistent"
    assert len(traffic) == before


def test_listagem_429_inf_grava_bloqueio_persistente(tmp_path):
    def grid(request):
        return httpx.Response(
            429, headers={"Retry-After": "inf"}, content=BODY_SECRET, request=request
        )

    run, traffic = run_factory(proposta, tmp_path, portal_handler(HTML, grid=grid))
    result = run()
    assert result["status"] == "blocked_persistent"
    assert result["circuit_retry_after"] is None
    listing_failure = next(f for f in result["failures"] if f["stage"] == "listing")
    assert listing_failure["persistent"] is True and listing_failure["retry_after_seconds"] is None
    before = len(traffic)
    run()
    assert len(traffic) == before


def test_evidencia_sem_corpo_de_resposta_nem_dados_sensiveis(tmp_path):
    def download(request):
        if request.url.path == "/blank_abrir_pdf_pastafile/":
            return httpx.Response(
                429, headers={"Retry-After": "inf"}, content=BODY_SECRET, request=request
            )
        return httpx.Response(500, request=request)

    run, _ = run_factory(proposta, tmp_path, portal_handler(HTML, download=download))
    run()
    text = manifest_path(tmp_path).read_text(encoding="utf-8")
    assert BODY_SECRET not in text
    saved = load_manifest(tmp_path)
    failure = next(f for f in saved["failures"] if f["stage"] == "download")
    assert failure["http_status"] == 429
    assert failure["error"] == "HTTP 429; fila interrompida"


# ---------- liberação explícita ----------


def _persistent_run(tmp_path, *, mode):
    def download(request):
        if request.url.path == "/blank_abrir_pdf_pastafile/":
            if mode["blocked"]:
                return httpx.Response(429, headers={"Retry-After": "inf"}, request=request)
            return httpx.Response(
                200,
                content=mode["pdf"],
                headers={"Content-Type": "application/pdf"},
                request=request,
            )
        return httpx.Response(500, request=request)

    return run_factory(proposta, tmp_path, portal_handler(HTML, download=download))


def test_liberacao_sem_ator_ou_motivo_e_recusada(tmp_path):
    mode = {"blocked": True, "pdf": b""}
    run, _ = _persistent_run(tmp_path, mode=mode)
    run()
    with pytest.raises(ValueError):
        proposta.release_persistent_block(tmp_path / "study-g1", actor="", reason="x")
    with pytest.raises(ValueError):
        proposta.release_persistent_block(tmp_path / "study-g1", actor="ana", reason="   ")
    assert load_manifest(tmp_path)["circuit_persistent"] is True


def test_liberacao_explicita_permite_retomada_e_preserva_evidencia(tmp_path):
    from tests.extract.test_pdf_engine import make_pdf

    mode = {"blocked": True, "pdf": make_pdf(["conteudo liberado"])}
    run, traffic = _persistent_run(tmp_path, mode=mode)
    run()
    before_release = load_manifest(tmp_path)
    failures_before = list(before_release["failures"])
    blocks_before = list(before_release["blocks"])

    released = proposta.release_persistent_block(
        tmp_path / "study-g1", actor="operador-teste", reason="portal liberou o acesso (teste)"
    )
    assert released["status"] == "partial" and released["circuit_persistent"] is False
    assert released["block_releases"][-1]["actor"] == "operador-teste"
    assert released["failures"][: len(failures_before)] == failures_before
    assert released["blocks"][: len(blocks_before)] == blocks_before

    mode["blocked"] = False
    before = len(traffic)
    result = run()
    assert len(traffic) > before
    assert result["issues"][0]["files"][0]["status"] == "stored"


def test_liberacao_sem_bloqueio_persistente_e_recusada(tmp_path):
    run, _ = run_factory(
        proposta, tmp_path, portal_handler(HTML, download=lambda r: httpx.Response(500, request=r))
    )
    run()  # 500 final, não é bloqueio persistente
    with pytest.raises(proposta.AcquisitionError):
        proposta.release_persistent_block(tmp_path / "study-g1", actor="ana", reason="x")


def test_cli_recusa_liberacao_sem_ator_e_aceita_com_ator_e_motivo(tmp_path):
    mode = {"blocked": True, "pdf": b""}
    run, _ = _persistent_run(tmp_path, mode=mode)
    run()
    root = str(tmp_path / "study-g1")
    assert (
        proposta.main(
            ["--root", root, "--release-persistent-block", "--actor", "", "--reason", "x"]
        )
        == 2
    )
    assert load_manifest(tmp_path)["circuit_persistent"] is True
    assert (
        proposta.main(
            [
                "--root",
                root,
                "--release-persistent-block",
                "--actor",
                "ana",
                "--reason",
                "liberado pelo coordenador",
            ]
        )
        == 0
    )
    assert load_manifest(tmp_path)["circuit_persistent"] is False
