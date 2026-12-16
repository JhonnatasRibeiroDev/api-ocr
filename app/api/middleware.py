"""Middleware de contexto de requisição: `request_id` e log de acesso.

ASGI puro (não `BaseHTTPMiddleware`) para não interferir em streaming de respostas grandes,
como o download de originais e exportações.
"""

import re
import time
import uuid

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.logging import bind_context, clear_context, get_logger

REQUEST_ID_HEADER = "X-Request-ID"
# IDs vindos do cliente entram em logs e headers: aceitar só um alfabeto seguro evita injeção de
# linhas de log e de headers.
_VALID_REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{8,128}")
# Probes disparam a cada poucos segundos; logar cada um no nível INFO só gera ruído.
_QUIET_PATHS = frozenset({"/api/v1/health", "/api/v1/ready"})

logger = get_logger(__name__)


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = Headers(scope=scope).get(REQUEST_ID_HEADER)
        if incoming and _VALID_REQUEST_ID.fullmatch(incoming):
            request_id = incoming
        else:
            request_id = uuid.uuid4().hex
        # `scope["state"]` sobrevive até o ServerErrorMiddleware, que roda depois de o contexto
        # de log já ter sido limpo; é de lá que o handler de erro 500 lê o ID.
        scope.setdefault("state", {})["request_id"] = request_id

        clear_context()
        bind_context(request_id=request_id)

        status_code = 500
        started = time.perf_counter()

        async def send_with_request_id(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                MutableHeaders(scope=message)[REQUEST_ID_HEADER] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        except Exception:
            logger.exception("request_failed", method=scope["method"], path=scope["path"])
            raise
        finally:
            log = logger.debug if scope["path"] in _QUIET_PATHS else logger.info
            log(
                "request_completed",
                method=scope["method"],
                path=scope["path"],
                status_code=status_code,
                duration_ms=round((time.perf_counter() - started) * 1000, 2),
            )
            clear_context()
