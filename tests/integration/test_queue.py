"""Fila real: API -> Redis -> worker Celery -> resultado.

O worker é um subprocesso iniciado com o mesmo comando da imagem Docker (prefork, concorrência 1),
falando com um Redis real. Nada de modo eager nem de broker em memória.
"""

import os
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from celery import Celery

from app.core.logging import bind_context
from app.workers.celery_app import create_celery_app
from tests.conftest import make_settings
from tests.integration.worker_helpers import (
    SHUTDOWN_TIMEOUT,
    running_worker,
    wait_until_worker_answers,
)


@pytest.fixture
def client_app(redis_url: str, postgres_url: str) -> Iterator[Celery]:
    """App Celery do lado do cliente (a API), ligada ao Redis do teste."""
    app = create_celery_app(make_settings(database_url=postgres_url, redis_url=redis_url))
    yield app
    app.close()


def test_task_travels_through_redis_and_is_executed_by_a_real_worker(
    redis_url: str, postgres_url: str, client_app: Celery, tmp_path: Path
) -> None:
    with running_worker(redis_url, postgres_url, tmp_path / "worker.log") as worker:
        wait_until_worker_answers(client_app, worker.process)

        result = client_app.send_task("system.ping", args=["olá"]).get(timeout=30)

        assert result["reply"] == "olá"
        assert result["worker_pid"] != os.getpid()  # executou no processo do worker
        assert worker.stop() == 0


def test_request_id_travels_from_the_publisher_to_the_worker_logs(
    redis_url: str, postgres_url: str, client_app: Celery, tmp_path: Path
) -> None:
    with running_worker(redis_url, postgres_url, tmp_path / "worker.log") as worker:
        wait_until_worker_answers(client_app, worker.process)

        bind_context(request_id="req-from-api-0001")
        client_app.send_task("system.ping", args=["correlação"]).get(timeout=30)
        worker.stop()

        received = [e for e in worker.log_events() if e.get("event") == "ping_received"]
        assert len(received) == 1
        assert received[0]["request_id"] == "req-from-api-0001"
        assert received[0]["task_name"] == "system.ping"
        assert "task_id" in received[0]


def test_worker_shuts_down_gracefully_on_sigterm_with_exit_code_zero(
    redis_url: str, postgres_url: str, client_app: Celery, tmp_path: Path
) -> None:
    with running_worker(redis_url, postgres_url, tmp_path / "worker.log") as worker:
        wait_until_worker_answers(client_app, worker.process)
        started = time.monotonic()
        assert worker.stop() == 0
        assert time.monotonic() - started < SHUTDOWN_TIMEOUT


def test_worker_logs_are_structured_json_not_celery_default_format(
    redis_url: str, postgres_url: str, client_app: Celery, tmp_path: Path
) -> None:
    with running_worker(redis_url, postgres_url, tmp_path / "worker.log") as worker:
        wait_until_worker_answers(client_app, worker.process)
        client_app.send_task("system.ping", args=["json"]).get(timeout=30)
        worker.stop()

        events = worker.log_events()
        assert any(e.get("logger") == "app.workers.tasks" for e in events)
        assert all("timestamp" in e and "level" in e for e in events)
