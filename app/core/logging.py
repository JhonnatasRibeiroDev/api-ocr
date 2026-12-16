"""Logs estruturados (structlog) e contexto de correlação.

Todo log, inclusive o de uvicorn, Celery e SQLAlchemy, passa pelo mesmo formatador. O contexto
(`request_id`, `job_id`, `document_id`, ...) vem de `contextvars` e entra automaticamente em
cada linha emitida enquanto estiver vinculado.
"""

import logging
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import structlog
from structlog.typing import Processor

from app.core.config import LogFormat, LogLevel

# Loggers que instalam handlers próprios; devolvemos o controle ao logger raiz.
_FOREIGN_LOGGERS = ("uvicorn", "uvicorn.error", "celery", "alembic")
_NOISY_LOGGERS = {"sqlalchemy.engine": logging.WARNING, "httpx": logging.WARNING}


def configure_logging(level: LogLevel = "INFO", fmt: LogFormat = "json") -> None:
    shared: list[Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
    ]
    renderer: Processor
    if fmt == "json":
        renderer = structlog.processors.JSONRenderer()
        # show_locals=False é essencial: por padrão o traceback grava as variáveis locais de cada
        # frame, e elas contêm senhas, tokens e headers (Authorization) da requisição.
        exc_processor: Processor = structlog.processors.ExceptionRenderer(
            structlog.tracebacks.ExceptionDictTransformer(show_locals=False)
        )
    else:
        renderer = structlog.dev.ConsoleRenderer()
        exc_processor = structlog.processors.format_exc_info

    structlog.configure(
        processors=[*shared, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            exc_processor,
            renderer,
        ],
    )
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)

    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)

    for name in _FOREIGN_LOGGERS:
        foreign = logging.getLogger(name)
        foreign.handlers = []
        foreign.propagate = True
    # O log de acesso é emitido pelo middleware, com request_id e duração. O do uvicorn fica
    # desligado para não duplicar cada requisição.
    access = logging.getLogger("uvicorn.access")
    access.handlers = []
    access.propagate = False
    for name, noisy_level in _NOISY_LOGGERS.items():
        logging.getLogger(name).setLevel(max(noisy_level, logging.getLevelName(level)))


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    logger: structlog.stdlib.BoundLogger = structlog.stdlib.get_logger(name)
    return logger


def bind_context(**values: Any) -> None:
    """Vincula campos de correlação aos logs seguintes da requisição/tarefa atual."""
    structlog.contextvars.bind_contextvars(**values)


def clear_context() -> None:
    structlog.contextvars.clear_contextvars()


def get_context() -> dict[str, Any]:
    return dict(structlog.contextvars.get_contextvars())


def current_request_id() -> str | None:
    value = get_context().get("request_id")
    return value if isinstance(value, str) else None


@contextmanager
def log_context(**values: Any) -> Iterator[None]:
    """Vincula campos durante o bloco e restaura o estado anterior ao sair."""
    with structlog.contextvars.bound_contextvars(**values):
        yield
