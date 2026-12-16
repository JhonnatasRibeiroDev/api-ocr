"""Diagnóstico da fila: enfileira `system.ping` e espera o worker responder.

    python -m app.workers.smoke

Sai com 0 se o worker respondeu dentro do prazo, 1 caso contrário.
"""

import json
import sys

from app.core.logging import bind_context
from app.workers.celery_app import celery_app
from app.workers.tasks import ping

DEFAULT_TIMEOUT_SECONDS = 30


def main(timeout: float = DEFAULT_TIMEOUT_SECONDS) -> int:
    bind_context(request_id="smoke-queue-check")
    try:
        result = ping.delay("smoke").get(timeout=timeout)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": type(exc).__name__}), file=sys.stderr)  # noqa: T201
        return 1
    finally:
        celery_app.close()
    print(json.dumps({"ok": True, **result}))  # noqa: T201
    return 0


if __name__ == "__main__":
    sys.exit(main())
