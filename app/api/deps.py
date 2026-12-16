"""Dependências FastAPI. Recursos vivem em `app.state`, criados no lifespan."""

from collections.abc import Callable, Iterator
from typing import Annotated

from celery import Celery
from fastapi import Depends, Request, Response
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from redis import Redis
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import ApiSettings
from app.core.errors import Forbidden, TooManyRequests, Unauthorized
from app.domain.users import Scope
from app.security.principal import Principal
from app.security.rate_limit import RateLimiter, RateLimitResult
from app.services import auth as auth_service
from app.storage.base import Storage

bearer_scheme = HTTPBearer(auto_error=False, scheme_name="BearerAuth", description="JWT de acesso.")
api_key_scheme = APIKeyHeader(
    name="X-API-Key",
    auto_error=False,
    scheme_name="ApiKeyAuth",
    description="API Key de integração.",
)


def get_settings(request: Request) -> ApiSettings:
    settings: ApiSettings = request.app.state.settings
    return settings


def get_engine(request: Request) -> Engine:
    engine: Engine = request.app.state.engine
    return engine


def get_redis(request: Request) -> Redis:
    client: Redis = request.app.state.redis
    return client


def get_storage(request: Request) -> Storage:
    storage: Storage = request.app.state.storage
    return storage


def get_celery(request: Request) -> Celery:
    celery: Celery = request.app.state.celery
    return celery


def get_limiter(request: Request) -> RateLimiter:
    limiter: RateLimiter = request.app.state.limiter
    return limiter


def get_db(request: Request) -> Iterator[Session]:
    factory: sessionmaker[Session] = request.app.state.session_factory
    with factory() as session:  # sai sem commit = rollback; os serviços fazem commit explícito
        yield session


SettingsDep = Annotated[ApiSettings, Depends(get_settings)]
EngineDep = Annotated[Engine, Depends(get_engine)]
RedisDep = Annotated[Redis, Depends(get_redis)]
StorageDep = Annotated[Storage, Depends(get_storage)]
CeleryDep = Annotated[Celery, Depends(get_celery)]
LimiterDep = Annotated[RateLimiter, Depends(get_limiter)]
DbDep = Annotated[Session, Depends(get_db)]


def apply_rate_limit(response: Response | None, result: RateLimitResult) -> None:
    if response is not None:
        response.headers["X-RateLimit-Limit"] = str(result.limit)
        response.headers["X-RateLimit-Remaining"] = str(result.remaining)
        response.headers["X-RateLimit-Reset"] = str(result.reset_seconds)
    if not result.allowed:
        raise TooManyRequests(
            "Limite de requisições excedido. Aguarde antes de tentar novamente.",
            headers={
                "Retry-After": str(result.reset_seconds),
                "X-RateLimit-Limit": str(result.limit),
                "X-RateLimit-Remaining": "0",
                "X-RateLimit-Reset": str(result.reset_seconds),
            },
        )


def get_principal(
    db: DbDep,
    settings: SettingsDep,
    bearer: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    api_key: Annotated[str | None, Depends(api_key_scheme)],
) -> Principal:
    if api_key:
        return auth_service.principal_from_api_key(db, api_key)
    if bearer is not None:
        return auth_service.principal_from_bearer(db, settings, bearer.credentials)
    raise Unauthorized("Autenticação necessária.", code="authentication_required")


PrincipalDep = Annotated[Principal, Depends(get_principal)]


def authorize(scope: Scope | None = None) -> Callable[..., Principal]:
    """Autentica, confere o escopo e aplica o rate limit padrão do chamador."""

    def dependency(
        response: Response,
        principal: PrincipalDep,
        limiter: LimiterDep,
        settings: SettingsDep,
    ) -> Principal:
        if scope is not None and not principal.has_scope(scope):
            raise Forbidden(f"Permissão necessária: {scope.value}.", code="insufficient_scope")
        result = limiter.hit(
            f"default:{principal.rate_limit_id}", settings.rate_limit_default_per_minute
        )
        apply_rate_limit(response, result)
        return principal

    return dependency


def upload_rate_limit(
    response: Response, principal: PrincipalDep, limiter: LimiterDep, settings: SettingsDep
) -> None:
    """Cota própria de uploads, mais apertada que a geral."""
    result = limiter.hit(f"upload:{principal.rate_limit_id}", settings.rate_limit_upload_per_minute)
    apply_rate_limit(response, result)


UploadLimitDep = Annotated[None, Depends(upload_rate_limit)]
