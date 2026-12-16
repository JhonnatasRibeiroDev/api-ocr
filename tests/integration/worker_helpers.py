"""Worker Celery real em subprocesso, com o mesmo comando da imagem Docker."""

import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from celery import Celery

ROOT = Path(__file__).parents[2]
STARTUP_TIMEOUT = 60
SHUTDOWN_TIMEOUT = 30


class WorkerHandle:
    def __init__(self, process: subprocess.Popen[bytes], log_path: Path) -> None:
        self.process = process
        self.log_path = log_path

    def log_events(self) -> list[dict[str, object]]:
        events = []
        for line in self.log_path.read_text().splitlines():
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue  # linhas de banner do Celery, que não são JSON
        return events

    def stop(self) -> int:
        self.process.send_signal(signal.SIGTERM)
        return self.process.wait(timeout=SHUTDOWN_TIMEOUT)


@contextmanager
def running_worker(
    redis_url: str,
    database_url: str,
    log_path: Path,
    storage_root: Path | None = None,
) -> Iterator[WorkerHandle]:
    env = {
        **os.environ,
        "REDIS_URL": redis_url,
        "DATABASE_URL": database_url,
        "LOG_FORMAT": "json",
        "PYTHONPATH": str(ROOT),
    }
    if storage_root is not None:
        env["STORAGE_ROOT"] = str(storage_root)
    env.pop("JWT_SECRET", None)  # o worker nunca recebe o segredo do JWT, nem aqui
    with log_path.open("wb") as log:
        process = subprocess.Popen(  # comando fixo, sem entrada externa
            [
                sys.executable, "-m", "celery", "-A", "app.workers.celery_app", "worker",
                "--queues", "ocr", "--hostname", "worker@%h",
                "--without-gossip", "--without-mingle",
            ],
            env=env, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
        )  # fmt: skip
        handle = WorkerHandle(process, log_path)
        try:
            yield handle
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=10)


def wait_until_worker_answers(app: Celery, process: subprocess.Popen[bytes]) -> None:
    deadline = time.monotonic() + STARTUP_TIMEOUT
    while time.monotonic() < deadline:
        assert process.poll() is None, "o worker morreu durante a inicialização"
        if app.control.ping(timeout=1.0):
            return
    pytest.fail(f"worker não respondeu ao ping em {STARTUP_TIMEOUT}s")


def wait_for(condition, timeout: float = 30.0, interval: float = 0.2):  # type: ignore[no-untyped-def]
    """Espera `condition()` devolver algo verdadeiro e o devolve; falha com timeout."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = condition()
        if value:
            return value
        time.sleep(interval)
    pytest.fail(f"condição não satisfeita em {timeout}s")
