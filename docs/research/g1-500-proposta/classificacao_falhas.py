"""Proposta NÃO integrada: classificação de falhas de download da amostra G1.

Decisões por tipo verificável, sem classificar por nome de classe:

1. `isinstance` com as classes reais de app/modules/collector/portal.py;
2. atributo `status_code` do tipo int (somente PortalHTTPError o define neste projeto,
   verificado por grep; bool é ignorado);
3. qualquer outra exceção é "genérica": retentável por arquivo até `DEFAULT_RUN_BUDGET`
   execuções com falha, depois `failed_final`.

Diferenças em relação a scripts/acquire_study_sample.py atual, a integrar depois:
- 5xx passa a ser decidido por status, não pelo ramo `except PortalHTTPError`;
- falha genérica deixa de ser retentada indefinidamente (hoje `failed` volta em toda retomada);
- `persistent` do PortalRateLimited é repassado para o chamador (bloqueio sem fim previsto).
"""

from __future__ import annotations

from dataclasses import dataclass

from app.modules.collector.portal import (
    PortalCircuitOpen,
    PortalDownloadError,
    PortalError,
    PortalRateLimited,
    is_representable_block,
)

DEFAULT_COOLDOWN_SECONDS = 900
DOWNLOAD_ATTEMPTS = 5  # mesmo número usado por _stream_download para 5xx
DEFAULT_RUN_BUDGET = 2  # execuções com falha genérica antes de failed_final
TERMINAL_FILE_STATES = frozenset({"stored", "failed_final", "source_hash_missing", "blocked"})


@dataclass(frozen=True)
class Outcome:
    file_status: str
    stop_run: bool
    cooldown_seconds: float | None
    http_status: int | None
    attempts: int | None
    final: bool
    persistent: bool = False


def _int_status(exc: BaseException) -> int | None:
    status = getattr(exc, "status_code", None)
    if isinstance(status, bool) or not isinstance(status, int):
        return None
    return status


def classify_download_error(exc: BaseException, *, prior_failed_runs: int = 0) -> Outcome:
    """Classifica uma falha de download.

    `prior_failed_runs`: execuções anteriores em que este arquivo terminou com falha genérica.
    """
    if isinstance(exc, PortalRateLimited):
        # Persistente = o portal pediu algo não representável (inf, NaN, > 100 anos) ou o
        # PortalClient marcou assim. Nesse caso NÃO há prazo: cooldown=None e o chamador grava
        # bloqueio sem expiração, liberado só por ação explícita. Prazo finito segue exato.
        requested = (
            exc.requested_retry_after if exc.requested_retry_after is not None else exc.retry_after
        )
        persistent = bool(exc.persistent) or not is_representable_block(requested)
        cooldown = None if persistent else requested
        return Outcome("blocked", True, cooldown, exc.status_code, None, True, persistent)
    if isinstance(exc, PortalCircuitOpen):
        return Outcome("paused", True, DEFAULT_COOLDOWN_SECONDS, None, None, False)
    status = _int_status(exc)
    if status is not None:
        if status in (403, 429):
            return Outcome("blocked", True, DEFAULT_COOLDOWN_SECONDS, status, None, True)
        if status >= 500:
            return Outcome(
                "failed_final", True, DEFAULT_COOLDOWN_SECONDS, status, DOWNLOAD_ATTEMPTS, True
            )
        return Outcome("failed_final", False, None, status, 1, True)
    if isinstance(exc, PortalDownloadError):
        # Não é HTTP: sem tentativas medidas, não paralisa a execução.
        return Outcome("failed_final", False, None, None, None, True)
    if isinstance(exc, PortalError):
        # Timeout/rede esgotados: comportamento atual (final + pausa da execução).
        return Outcome("failed_final", True, DEFAULT_COOLDOWN_SECONDS, None, None, True)
    if prior_failed_runs + 1 >= DEFAULT_RUN_BUDGET:
        return Outcome("failed_final", False, None, None, None, True)
    return Outcome("failed", False, None, None, None, False)


def is_terminal(file_status: str) -> bool:
    return file_status in TERMINAL_FILE_STATES
