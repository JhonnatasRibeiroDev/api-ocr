from typing import Annotated, Any

from fastapi import APIRouter, Depends

from app.api.deps import CeleryDep, authorize
from app.core.errors import ServiceUnavailable
from app.schemas.common import ErrorResponse, OpenApiResponses
from app.schemas.engines import EnginesOut, WorkerEngineStatus
from app.security.principal import Principal

router = APIRouter(prefix="/engines", tags=["engines"])
_ERRORS: OpenApiResponses = {
    401: {"model": ErrorResponse},
    429: {"model": ErrorResponse},
    503: {"model": ErrorResponse},
}
Reader = Annotated[Principal, Depends(authorize())]


@router.get("", response_model=EnginesOut, responses=_ERRORS, summary="Lista motores por worker")
def list_engines(principal: Reader, celery: CeleryDep) -> EnginesOut:
    """Consulta os workers ativos sem importar bibliotecas ou carregar modelos no processo HTTP."""
    del principal
    try:
        replies: list[dict[str, Any]] = (
            celery.control.broadcast("ocr_engine_inventory", reply=True, timeout=2) or []
        )
    except Exception as error:
        raise ServiceUnavailable("Não foi possível consultar os workers.") from error
    workers = [
        WorkerEngineStatus(worker=name, **result)
        for reply in replies
        for name, result in reply.items()
        if isinstance(result, dict) and "engines" in result
    ]
    return EnginesOut(workers=workers)
