import json
import logging

import pytest

from app.core.logging import (
    bind_context,
    configure_logging,
    current_request_id,
    get_logger,
    log_context,
)


def _lines(capsys: pytest.CaptureFixture[str]) -> list[dict[str, object]]:
    return [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.strip()]


def test_json_logs_carry_bound_correlation_ids(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO", "json")
    bind_context(request_id="req-1", document_id="doc-9", job_id="job-3")
    get_logger("teste").info("evento_de_teste", extra_field=42)

    (line,) = _lines(capsys)
    assert line["event"] == "evento_de_teste"
    assert line["request_id"] == "req-1"
    assert line["document_id"] == "doc-9"
    assert line["job_id"] == "job-3"
    assert line["extra_field"] == 42
    assert line["level"] == "info"
    assert str(line["timestamp"]).endswith("Z")


def test_stdlib_loggers_of_third_parties_use_the_same_json_format(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging("INFO", "json")
    bind_context(request_id="req-2")
    logging.getLogger("uvicorn.error").info("mensagem do uvicorn")

    (line,) = _lines(capsys)
    assert line["event"] == "mensagem do uvicorn"
    assert line["request_id"] == "req-2"


def test_uvicorn_access_log_is_silenced_to_avoid_duplicating_ours(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging("INFO", "json")
    logging.getLogger("uvicorn.access").info("GET / 200")
    assert capsys.readouterr().out == ""


def test_log_level_filters_records(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("WARNING", "json")
    logger = get_logger("teste")
    logger.info("ignorado")
    logger.warning("mantido")
    assert [line["event"] for line in _lines(capsys)] == ["mantido"]


def test_exceptions_are_serialized_as_structured_json(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO", "json")
    try:
        raise ValueError("quebrou")
    except ValueError:
        get_logger("teste").exception("falha")

    (line,) = _lines(capsys)
    assert line["exception"][0]["exc_type"] == "ValueError"  # type: ignore[index]


def test_log_context_restores_previous_state() -> None:
    bind_context(request_id="externo")
    with log_context(request_id="interno"):
        assert current_request_id() == "interno"
    assert current_request_id() == "externo"


def test_tracebacks_never_include_local_variables(capsys: pytest.CaptureFixture[str]) -> None:
    """Variáveis locais de cada frame carregam senhas, tokens e headers: não podem ir para o log."""
    configure_logging("INFO", "json")

    def authenticate() -> None:
        password = "hunter2-segredo"  # noqa: F841
        authorization = "Bearer token-super-secreto"  # noqa: F841
        raise ValueError("falhou")

    try:
        authenticate()
    except ValueError:
        get_logger("teste").exception("falha")

    output = capsys.readouterr().out
    assert "hunter2-segredo" not in output
    assert "token-super-secreto" not in output
    assert '"locals"' not in output
    assert "ValueError" in output  # o traceback em si continua presente
