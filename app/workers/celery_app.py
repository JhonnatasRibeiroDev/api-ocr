"""Aplicação Celery.

Executa no container `worker`. A API importa este módulo só para enfileirar tarefas.

Decisões de robustez (ver docs/adr/0004-topologia-docker.md):
- `acks_late` + `reject_on_worker_lost`: se o worker morrer no meio de uma página, a tarefa volta
  para a fila em vez de se perder.
- `prefetch_multiplier=1`: com tarefas longas, evita que um worker reserve trabalho que não
  consegue começar.
- Serialização só em JSON: o broker nunca desserializa objetos arbitrários (pickle).
"""

from typing import Any

from celery import Celery
from celery.signals import before_task_publish, setup_logging, task_postrun, task_prerun

from app.core.config import Settings, get_settings
from app.core.logging import bind_context, clear_context, configure_logging, current_request_id
from app.workers import engine_status  # noqa: F401  (registra o comando de inspeção)

# Nome do header de mensagem que carrega o request_id da API até a tarefa.
REQUEST_ID_HEADER = "x_request_id"


def create_celery_app(settings: Settings | None = None) -> Celery:
    settings = settings or get_settings()
    redis_url = settings.redis_url.get_secret_value()

    app = Celery("ocr", broker=redis_url, backend=redis_url, include=["app.workers.tasks"])
    app.conf.update(
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        timezone="UTC",
        enable_utc=True,
        task_default_queue=settings.celery_queue,
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        task_track_started=True,
        worker_prefetch_multiplier=1,
        worker_concurrency=settings.celery_worker_concurrency,
        result_expires=settings.celery_result_ttl_seconds,
        broker_connection_retry_on_startup=True,
        # Publicar com o Redis fora do ar deve falhar rápido (a API devolve 503), não pendurar.
        broker_connection_timeout=3,
        task_publish_retry_policy={
            "max_retries": 2,
            "interval_start": 0,
            "interval_step": 0.2,
            "interval_max": 0.5,
        },
        broker_transport_options={"visibility_timeout": 3600, "socket_connect_timeout": 3},
    )
    return app


celery_app = create_celery_app()


@setup_logging.connect
def _configure_worker_logging(**_: Any) -> None:
    # Conectar neste sinal faz o Celery não aplicar a configuração de logging dele.
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)


@before_task_publish.connect
def _propagate_request_id(headers: dict[str, Any] | None = None, **_: Any) -> None:
    """Anexa o request_id da requisição HTTP à mensagem, para correlacionar API e worker."""
    request_id = current_request_id()
    if request_id and headers is not None:
        headers[REQUEST_ID_HEADER] = request_id


@task_prerun.connect
def _bind_task_context(task_id: str, task: Any, **_: Any) -> None:
    clear_context()
    context: dict[str, Any] = {"task_id": task_id, "task_name": task.name}
    request_id = getattr(task.request, REQUEST_ID_HEADER, None)
    if request_id:
        context["request_id"] = request_id
    bind_context(**context)


@task_postrun.connect
def _clear_task_context(**_: Any) -> None:
    clear_context()
