"""Trilha de auditoria: eventos de segurança e de ciclo de vida, no mesmo log estruturado.

Cada evento sai como `event="audit"` com um `action` estável, para ser filtrado e retido à parte.
Nunca registrar senhas, tokens ou chaves.
"""

import uuid
from typing import Any

from app.core.logging import get_logger

_logger = get_logger("audit")


def audit(action: str, *, actor_id: uuid.UUID | str | None = None, **fields: Any) -> None:
    _logger.info("audit", action=action, actor_id=str(actor_id) if actor_id else None, **fields)
