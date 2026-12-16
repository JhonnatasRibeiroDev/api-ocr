from celery.signals import before_task_publish

from app.core.logging import bind_context
from app.workers.celery_app import REQUEST_ID_HEADER, celery_app


def test_worker_loads_the_task_module_and_registers_ping_under_its_public_name() -> None:
    # `include=[...]` é preguiçoso: o worker importa os módulos no start. Reproduzimos esse passo.
    celery_app.loader.import_default_modules()
    assert "system.ping" in celery_app.tasks


def test_queue_is_safe_for_long_running_ocr_work() -> None:
    conf = celery_app.conf
    assert conf.task_serializer == "json"
    assert list(conf.accept_content) == ["json"]  # nunca pickle
    assert conf.task_acks_late is True
    assert conf.task_reject_on_worker_lost is True
    assert conf.worker_prefetch_multiplier == 1
    assert conf.worker_concurrency == 1
    assert conf.task_default_queue == "ocr"


def test_request_id_of_the_current_request_is_added_to_published_messages() -> None:
    bind_context(request_id="req-publish-123")
    headers: dict[str, object] = {}
    before_task_publish.send(sender="system.ping", headers=headers)
    assert headers[REQUEST_ID_HEADER] == "req-publish-123"


def test_nothing_is_added_when_there_is_no_request_context() -> None:
    headers: dict[str, object] = {}
    before_task_publish.send(sender="system.ping", headers=headers)
    assert REQUEST_ID_HEADER not in headers
