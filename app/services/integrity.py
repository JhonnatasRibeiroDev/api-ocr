"""Verificação de integridade do original armazenado.

É a única etapa do processamento nesta fase: confirma que o arquivo guardado é exatamente o que
foi recebido. As etapas de extração, OCR e estrutura entram nas Fases 3 a 5.
"""

import hashlib
import time
from typing import Any

from app.storage.base import ObjectNotFoundError, Storage


class IntegrityCheckError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def verify_original(storage: Storage, *, key: str, sha256: str, size_bytes: int) -> dict[str, Any]:
    started = time.perf_counter()
    digest = hashlib.sha256()
    size = 0
    try:
        for chunk in storage.iter_chunks(key):
            size += len(chunk)
            digest.update(chunk)
    except ObjectNotFoundError:
        raise IntegrityCheckError(
            "original_missing", "O arquivo original não foi encontrado."
        ) from None
    if size != size_bytes or digest.hexdigest() != sha256:
        raise IntegrityCheckError(
            "integrity_mismatch", "O arquivo armazenado não corresponde ao que foi recebido."
        )
    return {
        "name": "integrity_check",
        "status": "completed",
        "duration_ms": round((time.perf_counter() - started) * 1000, 2),
    }
