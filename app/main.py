"""Ponto de entrada da API.

O container da API não carrega modelos OCR: nada importado aqui depende de `app.pipeline`.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from celery import Celery
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.body_limit import BodySizeLimitMiddleware
from app.api.errors import install_error_handlers, use_error_schema_for_validation
from app.api.middleware import RequestContextMiddleware
from app.api.v1.router import api_router
from app.core.config import ApiSettings, get_api_settings
from app.core.database import build_engine, build_session_factory
from app.core.logging import configure_logging, get_logger
from app.core.redis import build_redis
from app.security.rate_limit import RateLimiter
from app.storage.local import LocalStorage
from app.workers.celery_app import celery_app

API_V1_PREFIX = "/api/v1"

logger = get_logger(__name__)


def create_app(settings: ApiSettings | None = None, *, celery: Celery | None = None) -> FastAPI:
    settings = settings or get_api_settings()
    configure_logging(settings.log_level, settings.log_format)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # Engine e cliente Redis conectam sob demanda: a API sobe mesmo com dependências fora do
        # ar e reporta isso em /ready, em vez de morrer no start.
        app.state.settings = settings
        app.state.engine = build_engine(settings)
        app.state.session_factory = build_session_factory(app.state.engine)
        app.state.redis = build_redis(settings)
        app.state.limiter = RateLimiter(app.state.redis, enabled=settings.rate_limit_enabled)
        app.state.celery = celery or celery_app
        storage = LocalStorage(settings.storage_root)
        removed = storage.purge_stale_staging()
        app.state.storage = storage
        logger.info(
            "api_started",
            version=__version__,
            environment=settings.environment,
            stale_uploads_removed=removed,
        )
        try:
            yield
        finally:
            app.state.redis.close()
            app.state.engine.dispose()
            logger.info("api_stopped")

    app = FastAPI(
        title="OCR Platform API",
        version=__version__,
        description="Processamento documental local (OCR, estrutura e qualidade) via REST.",
        docs_url="/docs" if settings.docs_enabled else None,
        redoc_url="/redoc" if settings.docs_enabled else None,
        openapi_url=f"{API_V1_PREFIX}/openapi.json" if settings.docs_enabled else None,
        lifespan=lifespan,
    )

    # Ordem: o último adicionado é o mais externo. O request_id precisa envolver tudo, inclusive as
    # respostas de CORS e de 413, e o limite de corpo precisa agir antes de qualquer parsing.
    app.add_middleware(BodySizeLimitMiddleware, upload_limit=settings.max_request_bytes)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,  # necessário para o cookie de refresh
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-API-Key",
            "Idempotency-Key",
            "X-Request-ID",
        ],
        expose_headers=[
            "X-Request-ID",
            "X-RateLimit-Limit",
            "X-RateLimit-Remaining",
            "X-RateLimit-Reset",
            "Retry-After",
            "Location",
            "Idempotent-Replayed",
            "Content-Disposition",
        ],
    )
    app.add_middleware(RequestContextMiddleware)
    app.include_router(api_router, prefix=API_V1_PREFIX)

    install_error_handlers(app)
    use_error_schema_for_validation(app)

    return app
