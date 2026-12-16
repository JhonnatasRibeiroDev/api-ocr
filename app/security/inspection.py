"""Executa o inspetor em subprocesso e traduz o resultado. Ver app/security/inspector.py."""

import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.config import ApiSettings
from app.core.errors import Unprocessable
from app.core.logging import get_logger

logger = get_logger(__name__)

_INSPECTOR = Path(__file__).with_name("inspector.py")
# Ambiente mínimo: o filho não herda DATABASE_URL, JWT_SECRET nem nada do processo da API.
_CHILD_ENV = {"PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8"}
_MAX_OUTPUT_BYTES = 64 * 1024

_USER_MESSAGES = {
    "encrypted_pdf": "PDF protegido por senha não pode ser processado.",
    "too_many_pages": "O documento tem páginas demais.",
    "page_too_large": "Uma página excede o tamanho máximo permitido.",
    "invalid_file": "O arquivo está corrompido ou não é válido.",
    "resource_limit": "O arquivo excede os limites de inspeção.",
    "inspection_timeout": "A inspeção do arquivo demorou demais.",
    "inspection_failed": "O arquivo não pôde ser inspecionado com segurança.",
}


@dataclass(frozen=True)
class InspectionResult:
    kind: str
    pages: int
    max_page_pixels: int


def inspect_file(path: Path, kind: str, settings: ApiSettings, dpi: int) -> InspectionResult:
    command = [
        sys.executable, "-I", "-B", str(_INSPECTOR), kind, str(path),
        str(settings.max_pdf_pages), str(settings.max_page_pixels), str(dpi),
        str(settings.inspector_memory_limit_mb), str(settings.inspector_timeout_seconds),
    ]  # fmt: skip
    try:
        completed = subprocess.run(  # noqa: S603  (comando e argumentos são nossos, sem shell)
            command,
            capture_output=True,
            env=_CHILD_ENV,
            cwd="/",
            timeout=settings.inspector_timeout_seconds + 5,  # a margem deixa o CPU limit agir antes
            check=False,
        )
    except subprocess.TimeoutExpired:
        logger.warning("inspection_timeout", kind=kind)
        raise Unprocessable(
            _USER_MESSAGES["inspection_timeout"], code="inspection_timeout"
        ) from None

    result = _parse(completed.stdout[:_MAX_OUTPUT_BYTES])
    if result is None:
        # Sem JSON: o processo morreu (segfault, limite de CPU/memória, kill). É a razão de existir
        # do isolamento: a API continua de pé.
        logger.warning(
            "inspection_crashed",
            kind=kind,
            returncode=completed.returncode,
            stderr=completed.stderr[-500:].decode(errors="replace"),
        )
        raise Unprocessable(_USER_MESSAGES["inspection_failed"], code="inspection_failed")

    if not result.get("ok"):
        code = str(result.get("code", "inspection_failed"))
        raise Unprocessable(
            _USER_MESSAGES.get(code, _USER_MESSAGES["inspection_failed"]), code=code
        )

    return InspectionResult(
        kind=str(result["kind"]),
        pages=int(result["pages"]),
        max_page_pixels=int(result["max_page_pixels"]),
    )


def _parse(stdout: bytes) -> dict[str, Any] | None:
    lines = stdout.decode(errors="replace").strip().splitlines()
    if not lines:
        return None
    try:
        parsed = json.loads(lines[-1])
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None
