"""Erros de API com corpo padronizado: {"detail", "code", "request_id"}.

`detail` é legível por humanos; `code` é estável e pensado para clientes de máquina decidirem o
que fazer sem interpretar texto.
"""

from collections.abc import Mapping


class ApiError(Exception):
    status_code = 400
    code = "bad_request"

    def __init__(
        self,
        detail: str,
        *,
        code: str | None = None,
        status_code: int | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(detail)
        self.detail = detail
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code
        self.headers = dict(headers) if headers else None


class Unauthorized(ApiError):
    status_code = 401
    code = "unauthorized"

    def __init__(self, detail: str = "Credenciais ausentes ou inválidas.", **kw: object) -> None:
        headers = {"WWW-Authenticate": "Bearer"}
        super().__init__(detail, headers=headers, **kw)  # type: ignore[arg-type]


class Forbidden(ApiError):
    status_code = 403
    code = "forbidden"


class NotFound(ApiError):
    status_code = 404
    code = "not_found"


class Conflict(ApiError):
    status_code = 409
    code = "conflict"


class PayloadTooLarge(ApiError):
    status_code = 413
    code = "payload_too_large"


class UnsupportedMediaType(ApiError):
    status_code = 415
    code = "unsupported_media_type"


class Unprocessable(ApiError):
    status_code = 422
    code = "unprocessable"


class TooManyRequests(ApiError):
    status_code = 429
    code = "rate_limited"


class ServiceUnavailable(ApiError):
    status_code = 503
    code = "service_unavailable"
