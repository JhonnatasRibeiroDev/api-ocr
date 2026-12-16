"""Checagens de readiness das dependências da API."""

import time
from collections.abc import Callable

from redis import Redis
from sqlalchemy import Engine, text

from app.core.logging import get_logger
from app.schemas.health import DependencyCheck, ReadinessResponse

logger = get_logger(__name__)


def _timed_check(name: str, probe: Callable[[], object]) -> DependencyCheck:
    started = time.perf_counter()
    try:
        probe()
    except Exception as exc:
        # O cliente recebe só o tipo do erro. A mensagem completa vai para o log interno.
        logger.warning("readiness_check_failed", dependency=name, error=str(exc), exc_info=True)
        return DependencyCheck(
            status="down",
            latency_ms=round((time.perf_counter() - started) * 1000, 2),
            error=type(exc).__name__,
        )
    return DependencyCheck(status="up", latency_ms=round((time.perf_counter() - started) * 1000, 2))


def check_postgres(engine: Engine) -> DependencyCheck:
    def probe() -> None:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))

    return _timed_check("postgres", probe)


def check_redis(client: Redis) -> DependencyCheck:
    return _timed_check("redis", client.ping)


def check_readiness(engine: Engine, redis_client: Redis) -> ReadinessResponse:
    checks = {
        "postgres": check_postgres(engine),
        "redis": check_redis(redis_client),
    }
    all_up = all(check.status == "up" for check in checks.values())
    return ReadinessResponse(status="ready" if all_up else "not_ready", checks=checks)
