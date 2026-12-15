"""Testes offline da proposta de classificação e da auditoria (sem rede, sem portal)."""

from auditoria_manifesto import audit
from classificacao_falhas import (
    DEFAULT_COOLDOWN_SECONDS,
    classify_download_error,
    is_terminal,
)
from app.modules.collector.portal import (
    PortalCircuitOpen,
    PortalDownloadError,
    PortalHTTPError,
    PortalRateLimited,
)


def test_http_500_is_final_from_status_code():
    outcome = classify_download_error(PortalHTTPError(500, "Erro temporário"))
    assert outcome.file_status == "failed_final"
    assert outcome.http_status == 500
    assert outcome.attempts == 5
    assert outcome.final is True
    assert outcome.stop_run is True
    assert outcome.cooldown_seconds == DEFAULT_COOLDOWN_SECONDS


def test_other_4xx_is_final_for_file_without_pausing_run():
    outcome = classify_download_error(PortalHTTPError(404, "Erro HTTP"))
    assert (outcome.file_status, outcome.stop_run, outcome.attempts) == ("failed_final", False, 1)


def test_403_and_429_block_run_and_honor_retry_after():
    rate = PortalRateLimited(429, 120.0)
    outcome = classify_download_error(rate)
    assert outcome.file_status == "blocked"
    assert outcome.stop_run is True
    assert outcome.cooldown_seconds == 120.0
    assert outcome.persistent is False

    forbidden = classify_download_error(PortalHTTPError(403, "proibido"))
    assert forbidden.file_status == "blocked"


def test_persistent_block_is_propagated_with_bounded_cooldown():
    exc = PortalRateLimited(429, 3.0e9, requested_retry_after=float("inf"), persistent=True)
    outcome = classify_download_error(exc)
    assert outcome.persistent is True
    # Sem prazo: o chamador grava bloqueio persistente, nunca um timedelta a partir de inf.
    assert outcome.cooldown_seconds is None


def test_circuit_open_pauses_file_without_marking_final():
    outcome = classify_download_error(PortalCircuitOpen("aberto"))
    assert (outcome.file_status, outcome.stop_run, outcome.final) == ("paused", True, False)
    assert not is_terminal(outcome.file_status)


def test_lookalike_class_name_without_status_is_not_decided_by_name():
    # Nome igual a PortalHTTPError, mas sem status_code int: tratado como genérico.
    lookalike = type("PortalHTTPError", (Exception,), {})("imitação")
    outcome = classify_download_error(lookalike, prior_failed_runs=0)
    assert outcome.file_status == "failed"
    assert outcome.http_status is None


def test_generic_failure_is_retryable_once_then_final_after_budget():
    first = classify_download_error(ValueError("x"), prior_failed_runs=0)
    assert first.file_status == "failed"
    assert not is_terminal(first.file_status)
    assert first.stop_run is False

    second = classify_download_error(ValueError("x"), prior_failed_runs=1)
    assert second.file_status == "failed_final"
    assert is_terminal(second.file_status)


def test_download_error_without_http_status_is_final_without_invented_attempts():
    outcome = classify_download_error(PortalDownloadError("PDF inválido"))
    assert outcome.file_status == "failed_final"
    assert outcome.attempts is None
    assert outcome.stop_run is False


def test_boolean_status_code_is_ignored():
    bool_status = type("Weird", (Exception,), {"status_code": True})("x")
    outcome = classify_download_error(bool_status, prior_failed_runs=0)
    assert outcome.file_status == "failed"
    assert outcome.http_status is None


def test_audit_flags_records_not_reproducible_by_current_code():
    manifest = {
        "failures": [
            {
                "stage": "listing",
                "error_type": "PortalParseError",
                "error": "Não foi possível determinar o total para paginar a listagem",
            },
            {"stage": "download", "error_type": "ManualPause", "error": "pausa"},
            {
                "stage": "download_or_bronze_validation",
                "error_type": "PortalHTTPError",
                "error": "PortalHTTPError",
            },
        ],
        "issues": [
            {
                "issue_id": "a",
                "status": "pending",
                "files": [{"status": "stored", "portal_hash": "1" * 32}],
            },
            {
                "issue_id": "b",
                "status": "partial",
                "files": [{"status": "failed", "portal_hash": "2" * 32}],
            },
        ],
    }
    rules = sorted(item["rule"] for item in audit(manifest))
    assert rules == sorted(
        [
            "unknown_parse_message",
            "unknown_error_type",
            "http_error_without_status",
            "issue_status_not_terminal",
            "generic_failure_retried_forever",
        ]
    )


def test_audit_accepts_records_the_current_code_can_produce():
    manifest = {
        "failures": [
            {
                "stage": "download_or_bronze_validation",
                "error_type": "PortalHTTPError",
                "error": "HTTP 500; solicitação não concluída",
                "http_status": 500,
                "final": True,
                "attempts": 5,
            },
        ],
        "issues": [
            {
                "issue_id": "c",
                "status": "partial",
                "files": [{"status": "failed_final", "portal_hash": "3" * 32}],
            },
        ],
    }
    assert audit(manifest) == []
