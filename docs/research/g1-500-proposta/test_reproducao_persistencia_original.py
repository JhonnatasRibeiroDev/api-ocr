"""Reprodução OFFLINE dos defeitos do script ATUAL (scripts/acquire_study_sample.py).

Somente leitura do script original; nada é gravado fora de tmp_path. Estes testes documentam o
comportamento atual: `xfail`-like por design, usam asserções sobre o defeito observado.
"""

import httpx
import pytest

import scripts.acquire_study_sample as original
from harness_persistencia import (
    expire_cooldown,
    listing,
    load_manifest,
    portal_handler,
    run_factory,
)

HTML = listing("f" * 32)


def test_defeito_robots_retry_after_inf_levanta_overflow(tmp_path):
    # Retry-After: inf no robots.txt -> _set_circuit_cooldown(inf) -> timedelta(inf) estoura.
    def robots(request):
        return httpx.Response(429, headers={"Retry-After": "inf"}, request=request)

    run, _ = run_factory(original, tmp_path, portal_handler(HTML, robots=robots))
    with pytest.raises(OverflowError):
        run()


def test_defeito_robots_retry_after_gigante_levanta_overflow(tmp_path):
    def robots(request):
        return httpx.Response(429, headers={"Retry-After": "1e20"}, request=request)

    run, _ = run_factory(original, tmp_path, portal_handler(HTML, robots=robots))
    with pytest.raises(OverflowError):
        run()


def test_defeito_bloqueio_finito_nunca_retoma_apos_prazo(tmp_path):
    # Retry-After finito de 3600 s: após o prazo, a execução ainda não toca o portal,
    # porque o status 'blocked' retorna cedo antes de checar o cooldown.
    def download(request):
        if request.url.path == "/blank_abrir_pdf_pastafile/":
            return httpx.Response(429, headers={"Retry-After": "3600"}, request=request)
        return httpx.Response(500, request=request)

    run, traffic = run_factory(original, tmp_path, portal_handler(HTML, download=download))
    first = run()
    assert first["status"] == "blocked"
    expire_cooldown(tmp_path)
    before = len(traffic)
    resumed = run()
    assert resumed["status"] == "blocked"
    assert len(traffic) == before  # defeito: deveria retomar após o prazo finito


def test_bloqueio_inf_no_download_grava_prazo_de_100_anos_sem_expiracao_explicita(tmp_path):
    # Comportamento atual: o placeholder finito (100 anos) vira o prazo gravado no manifesto.
    def download(request):
        if request.url.path == "/blank_abrir_pdf_pastafile/":
            return httpx.Response(429, headers={"Retry-After": "inf"}, request=request)
        return httpx.Response(500, request=request)

    run, _ = run_factory(original, tmp_path, portal_handler(HTML, download=download))
    first = run()
    manifest = load_manifest(tmp_path)
    assert first["status"] == "blocked"
    assert manifest.get("circuit_persistent") is None  # o script atual não tem o marcador
    from datetime import datetime, timezone

    deadline = datetime.fromisoformat(manifest["circuit_retry_after"])
    assert (deadline - datetime.now(timezone.utc)).days > 365 * 50
