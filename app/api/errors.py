"""Formato único de erro da API: `{"detail", "code", "request_id"}` (+ `errors` na validação).

Sem isto, o cliente veria três formas diferentes: a nossa, a lista do FastAPI para 422 (que ainda
devolve o valor enviado em `input`) e o `{"detail": "Not Found"}` do Starlette.
"""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.middleware import REQUEST_ID_HEADER
from app.core.errors import ApiError

_HTTP_CODES = {
    400: "bad_request",
    404: "route_not_found",
    405: "method_not_allowed",
    406: "not_acceptable",
}


def _request_id(request: Request) -> str | None:
    value = request.scope.get("state", {}).get("request_id")
    return value if isinstance(value, str) else None


def _body(detail: str, code: str, request: Request, **extra: Any) -> dict[str, Any]:
    return {"detail": detail, "code": code, "request_id": _request_id(request), **extra}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def api_error(request: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_body(exc.detail, exc.code, request),
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Só localização, mensagem e tipo. Nunca `input`: devolveria (e deixaria em logs de proxy)
        # a senha, o token ou o conteúdo que o cliente acabou de enviar.
        errors = [{"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in exc.errors()]
        return JSONResponse(
            status_code=422,
            content=_body("Requisição inválida.", "validation_error", request, errors=errors),
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _HTTP_CODES.get(exc.status_code, "http_error")
        return JSONResponse(
            status_code=exc.status_code,
            content=_body(str(exc.detail), code, request),
            headers=exc.headers,
        )

    @app.exception_handler(Exception)
    async def unhandled_exception(request: Request, _exc: Exception) -> JSONResponse:
        # O traceback já foi logado pelo middleware, com request_id. O cliente só recebe o ID.
        request_id = _request_id(request)
        return JSONResponse(
            status_code=500,
            content=_body("Internal Server Error", "internal_error", request),
            headers={REQUEST_ID_HEADER: request_id} if request_id else None,
        )


def use_error_schema_for_validation(app: FastAPI) -> None:
    """Faz o OpenAPI anunciar `ErrorResponse` no 422, em vez do `HTTPValidationError` do FastAPI."""
    default_openapi = app.openapi

    def openapi() -> dict[str, Any]:
        if app.openapi_schema is not None:
            return app.openapi_schema
        schema = default_openapi()
        error_ref = {"$ref": "#/components/schemas/ErrorResponse"}
        for path_item in schema.get("paths", {}).values():
            for operation in path_item.values():
                response = operation.get("responses", {}).get("422")
                if response and "content" in response:
                    response["content"] = {"application/json": {"schema": error_ref}}
        schemas = schema.get("components", {}).get("schemas", {})
        for unused in ("HTTPValidationError", "ValidationError"):
            schemas.pop(unused, None)
        return schema

    app.openapi = openapi  # type: ignore[method-assign]
