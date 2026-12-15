"""Auditoria SOMENTE LEITURA do manifesto da amostra G1. Não faz requisições ao portal.

Uso: python auditoria_manifesto.py [caminho/manifest.json]
Compara os registros do manifesto com o vocabulário que o código atual (portal.py e
acquire_study_sample.py) consegue produzir e aponta registros não reproduzíveis por ele.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

DEFAULT_MANIFEST = Path("data/study-g1/manifest.json")

KNOWN_ERROR_TYPES = frozenset(
    {
        "PortalParseError",
        "PortalHTTPError",
        "PortalRateLimited",
        "PortalCircuitOpen",
        "PortalDownloadError",
        "PortalError",
        "AcquisitionError",
        "RobotsBlocked",
    }
)
# Mensagens fixas de PortalParseError emitidas por app/modules/collector/portal.py.
KNOWN_PARSE_MESSAGES = frozenset(
    {
        "Resposta AJAX do portal não contém JSON válido",
        "Resposta AJAX não contém setValue[sc_grid_body]",
        "HTML inicial não contém script_case_init",
        "Portal não emitiu cookie PHPSESSID",
        "HTML inicial deve conter exatamente um span.sm_counter_total",
        "HTML inicial contém total de edições inválido",
        "HTML inicial contém contador total aninhado",
        "HTML inicial contém mais edições que o total declarado no contador",
        "Arquivo encontrado antes da edição correspondente",
        "Data de edição sem número mestre",
        "Resposta do portal contém data de edição inválida",
        "Sessão do portal não tem total de edições validado",
        "Bloco da listagem excede a quantidade declarada",
        "Bloco da listagem excede o tamanho solicitado",
        "Listagem contém mais edições que o contador da sessão",
        "Quantidade paginada diverge do contador da sessão; listagem incompleta",
        "Total informado diverge do contador da sessão; paginação abortada",
    }
)
TERMINAL_FILE_STATES = frozenset({"stored", "failed_final", "source_hash_missing", "blocked"})


def audit(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []

    for index, failure in enumerate(manifest.get("failures", [])):
        where = f"failures[{index}]"
        error_type = failure.get("error_type")
        if error_type not in KNOWN_ERROR_TYPES:
            findings.append(
                {
                    "rule": "unknown_error_type",
                    "where": where,
                    "detail": f"error_type {error_type!r} não existe no código atual",
                }
            )
        if error_type == "PortalParseError" and failure.get("error") not in KNOWN_PARSE_MESSAGES:
            findings.append(
                {
                    "rule": "unknown_parse_message",
                    "where": where,
                    "detail": f"mensagem {failure.get('error')!r} não existe no código atual",
                }
            )
        if error_type in {"PortalHTTPError", "PortalRateLimited"} and "http_status" not in failure:
            findings.append(
                {
                    "rule": "http_error_without_status",
                    "where": where,
                    "detail": (
                        f"{error_type} sem http_status; o código atual sempre grava http_status "
                        "para exceções HTTP"
                    ),
                }
            )

    for issue in manifest.get("issues", []):
        issue_id = issue.get("issue_id")
        files = issue.get("files", [])
        if (
            issue.get("status") == "pending"
            and files
            and all(f.get("status") == "stored" for f in files)
        ):
            findings.append(
                {
                    "rule": "issue_status_not_terminal",
                    "where": issue_id,
                    "detail": "edição com todos os PDFs armazenados continua com status 'pending'",
                }
            )
        for file in files:
            if file.get("status") == "failed":
                findings.append(
                    {
                        "rule": "generic_failure_retried_forever",
                        "where": issue_id,
                        "detail": (
                            f"arquivo {file.get('portal_hash')} em 'failed' (não terminal): "
                            "é retentado em toda retomada"
                        ),
                    }
                )
    return findings


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    path = Path(args[0]) if args else DEFAULT_MANIFEST
    manifest = json.loads(path.read_text(encoding="utf-8"))
    findings = audit(manifest)
    print(f"Registros auditados: {path}")
    if not findings:
        print("Nenhuma divergência com o código atual.")
        return 0
    counts: dict[str, int] = {}
    for item in findings:
        counts[item["rule"]] = counts.get(item["rule"], 0) + 1
    print("Divergências por regra:")
    for rule, count in counts.items():
        print(f"- {rule}: {count}")
    print("Detalhes (uma linha por regra e registro; regras repetidas são resumidas):")
    for item in findings:
        if item["rule"] == "issue_status_not_terminal":
            continue
        print(f"- [{item['rule']}] {item['where']}: {item['detail']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
