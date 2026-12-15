import ipaddress
import logging
import time
import uuid
from collections.abc import Mapping
from contextlib import asynccontextmanager

import redis
import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter
from sqlalchemy import text
from starlette.exceptions import HTTPException

from app.api.v1.controllers.sources import router as sources_router
from app.core.collector_metrics import render_metrics
from app.core.config import settings
from app.core.database import engine
from app.schemas.envelope import Envelope, ErrorDetail, ErrorEnvelope

REQUESTS = Counter("argos_http_requests_total", "Requisições HTTP", ["method", "status"])
logger = structlog.get_logger()


@asynccontextmanager
async def lifespan(app: FastAPI):
    logging.basicConfig(level=settings.LOG_LEVEL)
    structlog.configure(
        processors=[
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.JSONRenderer(),
        ]
    )
    yield
    engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.PROJECT_NAME,
        version="0.1.0",
        openapi_url="/api/v1/openapi.json",
        docs_url="/api/v1/docs",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.BACKEND_CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-API-Key", "X-Request-Id"],
        expose_headers=["X-Trace-ID", "X-Request-Id", "Retry-After"],
    )

    @app.middleware("http")
    async def trace_request(request: Request, call_next):
        trace_id = str(uuid.uuid4())
        request.state.trace_id = trace_id
        started = time.monotonic()
        response = await call_next(request)
        response.headers["X-Trace-ID"] = trace_id
        REQUESTS.labels(request.method, str(response.status_code)).inc()
        logger.info(
            "http_request",
            method=request.method,
            path=getattr(request.scope.get("route"), "path", "<unmatched>"),
            status=response.status_code,
            duration_ms=round((time.monotonic() - started) * 1000),
            trace_id=trace_id,
        )
        return response

    def error_response(
        request: Request,
        status: int,
        message: str,
        errors: list[ErrorDetail],
        headers: Mapping[str, str] | None = None,
    ):
        body = ErrorEnvelope(
            message=message,
            errors=errors,
            trace_id=getattr(request.state, "trace_id", str(uuid.uuid4())),
        )
        return JSONResponse(
            status_code=status,
            content=body.model_dump(mode="json", exclude_none=True),
            headers=headers,
        )

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        message = str(exc.detail)
        return error_response(
            request,
            exc.status_code,
            message,
            [
                ErrorDetail(
                    message=message, code="not_found" if exc.status_code == 404 else "http_error"
                )
            ],
            exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        errors = [
            ErrorDetail(
                message=str(e["msg"]), field=".".join(map(str, e["loc"])), code="validation_error"
            )
            for e in exc.errors()
        ]
        return error_response(request, 422, "Dados inválidos", errors)

    @app.exception_handler(Exception)
    async def internal_error(request: Request, exc: Exception):
        logger.error(
            "unhandled_error",
            error_type=type(exc).__name__,
            trace_id=getattr(request.state, "trace_id", None),
        )
        response = error_response(
            request,
            500,
            "Erro interno do servidor",
            [ErrorDetail(message="Erro interno do servidor", code="internal_error")],
        )
        response.headers["X-Trace-ID"] = getattr(request.state, "trace_id", "")
        return response

    @app.get("/api/v1/health", response_model=Envelope[dict[str, str]], tags=["health"])
    def health(response: Response):
        response.headers["Cache-Control"] = "no-store"
        return Envelope(data={"status": "ok"})

    @app.get("/api/v1/health/ready", response_model=Envelope[dict[str, str]], tags=["health"])
    def ready(response: Response):
        response.headers["Cache-Control"] = "no-store"
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            client = redis.Redis.from_url(
                settings.REDIS_URL, socket_connect_timeout=2, socket_timeout=2
            )
            try:
                client.ping()
            finally:
                client.close()
        except Exception:
            from fastapi import HTTPException as FastAPIHTTPException

            raise FastAPIHTTPException(
                status_code=503,
                detail="Serviço indisponível",
                headers={"Cache-Control": "no-store"},
            ) from None
        return Envelope(data={"status": "ok"})

    @app.get("/api/v1/metrics", include_in_schema=False)
    def metrics(request: Request):
        try:
            address = ipaddress.ip_address(request.client.host if request.client else "")
            allowed = any(
                address in ipaddress.ip_network(cidr) for cidr in settings.METRICS_ALLOWED_CIDRS
            )
        except ValueError:
            allowed = False
        if not allowed:
            raise HTTPException(status_code=403, detail="Acesso proibido")
        return Response(
            render_metrics(engine),
            headers={"Content-Type": CONTENT_TYPE_LATEST, "Cache-Control": "no-store"},
        )

    app.include_router(sources_router, prefix="/api/v1")
    return app


app = create_app()
