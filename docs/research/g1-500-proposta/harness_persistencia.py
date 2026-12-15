"""Harness offline (transporte falso, relógio falso) compartilhado pelos testes de persistência.

Não faz rede. Só escreve em diretórios temporários passados pelo chamador.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx

PORTAL_HASH = "f" * 32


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


class Traffic:
    """Conta todas as requisições que chegariam ao portal (inclusive robots)."""

    def __init__(self) -> None:
        self.paths: list[str] = []

    def __len__(self) -> int:
        return len(self.paths)


def run_factory(module, tmp_path: Path, handler, *, seed: int = 7):
    """Devolve (run, traffic). `run` chama module.acquire_sample sobre tmp_path/study-g1."""
    now = [0.0]
    traffic = Traffic()

    def clock():
        return now[0]

    def sleeper(delay):
        now[0] += delay

    def recording(request):
        traffic.paths.append(request.url.path)
        return handler(request)

    def client_factory(**kwargs):
        return httpx.Client(transport=httpx.MockTransport(recording), **kwargs)

    def run():
        return module.acquire_sample(
            root=tmp_path / "study-g1",
            seed=seed,
            as_of=date(2026, 12, 15),
            user_agent="TestAgent (+mailto:test@example.invalid)",
            base_url="https://portal.test",
            page_size=500,
            http_client_factory=client_factory,
            sleeper=sleeper,
            clock=clock,
        )

    return run, traffic


def portal_handler(html: str, *, robots=None, grid=None, download=None):
    """Handler padrão: robots 404 (ou `robots`), grid com `html`, download via `download`."""

    def handler(request):
        if request.url.path == "/robots.txt":
            return robots(request) if robots else httpx.Response(404, request=request)
        if request.method == "GET":
            if grid:
                return grid(request)
            return httpx.Response(
                200, content=html, headers={"Set-Cookie": "PHPSESSID=s"}, request=request
            )
        if request.url.path.endswith("/index.php"):
            return httpx.Response(
                200, json={"setValue": [{"field": "sc_grid_body", "value": html}]}, request=request
            )
        if download:
            return download(request)
        return httpx.Response(500, request=request)

    return handler


def manifest_path(tmp_path: Path) -> Path:
    return tmp_path / "study-g1" / "manifest.json"


def load_manifest(tmp_path: Path) -> dict:
    return json.loads(manifest_path(tmp_path).read_text(encoding="utf-8"))


def write_manifest(tmp_path: Path, data: dict) -> None:
    manifest_path(tmp_path).write_text(json.dumps(data), encoding="utf-8")


def expire_cooldown(tmp_path: Path) -> None:
    saved = load_manifest(tmp_path)
    saved["circuit_retry_after"] = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    write_manifest(tmp_path, saved)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)
