"""Limite de tamanho do corpo da requisição, aplicado ANTES de qualquer parsing.

Sem isso, o Starlette gravaria o multipart inteiro em disco antes de o endpoint poder recusá-lo,
e um cliente que mente no Content-Length (ou usa chunked) encheria o volume.
"""

import json

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import ApiError, PayloadTooLarge, Unauthorized

_UPLOAD_PREFIX = "/api/v1/documents"
_CREDENTIAL_HEADERS = frozenset({b"authorization", b"x-api-key"})
JSON_BODY_LIMIT = 1024 * 1024


class _BodyTooLarge(Exception):
    pass


class BodySizeLimitMiddleware:
    """Recusa corpos grandes e uploads anônimos antes de o framework ler o corpo.

    O FastAPI lê o corpo ANTES de resolver a autenticação. Sem este filtro, um cliente anônimo faria
    o servidor gravar em disco até o teto do corpo só para receber 401. A checagem de credencial
    aqui é só de presença (barata): a validação de verdade continua nas dependências. Uma credencial
    inválida ainda passa, e esse risco residual é limitado por este mesmo teto e pelo rate limit.
    """

    def __init__(self, app: ASGIApp, *, upload_limit: int) -> None:
        self.app = app
        self.upload_limit = upload_limit

    @staticmethod
    def _is_upload(scope: Scope) -> bool:
        return bool(scope["method"] == "POST" and scope["path"].startswith(_UPLOAD_PREFIX))

    def _limit_for(self, scope: Scope) -> int:
        return self.upload_limit if self._is_upload(scope) else JSON_BODY_LIMIT

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] in {"GET", "HEAD", "OPTIONS", "DELETE"}:
            await self.app(scope, receive, send)
            return

        if self._is_upload(scope) and not _CREDENTIAL_HEADERS & {k for k, _ in scope["headers"]}:
            error = Unauthorized("Autenticação necessária.", code="authentication_required")
            await self._reject(scope, send, error)
            return

        limit = self._limit_for(scope)
        too_large = PayloadTooLarge(
            f"O corpo da requisição excede o limite de {limit} bytes.", code="request_too_large"
        )
        declared = dict(scope["headers"]).get(b"content-length")
        if declared is not None and declared.isdigit() and int(declared) > limit:
            await self._reject(scope, send, too_large)
            return

        received = 0
        tripped = False  # o limite estourou durante a leitura
        response_started = False  # a aplicação já começou a responder ao cliente
        replaced = False  # a nossa resposta 413 tomou o lugar da resposta da aplicação

        async def counting_receive() -> Message:
            nonlocal received, tripped
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    tripped = True
                    raise _BodyTooLarge
            return message

        async def guarded_send(message: Message) -> None:
            nonlocal response_started, replaced
            if replaced:
                return  # descarta o resto da resposta que foi substituída
            if tripped and not response_started:
                # O FastAPI captura qualquer exceção ao ler o corpo e a transforma em 400
                # ("error parsing the body"); por isso a exceção não chega até o `except` abaixo.
                # Aqui o 400 (ou qualquer outra resposta) vira o 413 que o cliente merece.
                replaced = True
                await self._reject(scope, send, too_large)
                return
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, counting_receive, guarded_send)
        except _BodyTooLarge:
            if response_started:
                raise
            if not replaced:
                await self._reject(scope, send, too_large)

    async def _reject(self, scope: Scope, send: Send, error: ApiError) -> None:
        request_id = scope.get("state", {}).get("request_id")
        body = json.dumps(
            {"detail": error.detail, "code": error.code, "request_id": request_id}
        ).encode()
        headers = [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode()),
            (b"connection", b"close"),
        ]
        headers += [(k.lower().encode(), v.encode()) for k, v in (error.headers or {}).items()]
        await send({"type": "http.response.start", "status": error.status_code, "headers": headers})
        await send({"type": "http.response.body", "body": body})
