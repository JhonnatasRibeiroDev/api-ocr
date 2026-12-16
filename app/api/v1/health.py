from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app import __version__
from app.api.deps import EngineDep, RedisDep, SettingsDep
from app.schemas.health import HealthResponse, ReadinessResponse
from app.services.readiness import check_readiness

router = APIRouter(tags=["health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Liveness",
    description="Indica que o processo está no ar. Não consulta Postgres nem Redis.",
)
def health(settings: SettingsDep) -> HealthResponse:
    return HealthResponse(service=settings.service_name, version=__version__)


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    responses={503: {"model": ReadinessResponse, "description": "Alguma dependência está fora."}},
    summary="Readiness",
    description="Verifica Postgres e Redis. Responde 503 se qualquer um deles falhar.",
)
def ready(engine: EngineDep, redis_client: RedisDep) -> JSONResponse:
    # `def` e não `async def`: as checagens são bloqueantes e rodam no threadpool.
    result = check_readiness(engine, redis_client)
    status_code = 200 if result.status == "ready" else 503
    return JSONResponse(status_code=status_code, content=result.model_dump(mode="json"))
