import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import DbDep, authorize
from app.domain.jobs import JobStatus
from app.domain.users import Scope
from app.repositories import jobs as jobs_repo
from app.schemas.common import ErrorResponse, OpenApiResponses, Page
from app.schemas.documents import JobOut
from app.security.principal import Principal
from app.services import documents as service

router = APIRouter(prefix="/jobs", tags=["jobs"])
_ERRORS: OpenApiResponses = {
    401: {"model": ErrorResponse},
    403: {"model": ErrorResponse},
    429: {"model": ErrorResponse},
}

Reader = Annotated[Principal, Depends(authorize(Scope.JOBS_READ))]


@router.get("", response_model=Page[JobOut], responses=_ERRORS, summary="Lista jobs")
def list_jobs(
    principal: Reader,
    db: DbDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
    status: JobStatus | None = None,
    document_id: uuid.UUID | None = None,
) -> Page[JobOut]:
    rows, total = jobs_repo.list_page(
        db,
        owner_id=principal.owner_filter,
        status=status,
        document_id=document_id,
        limit=limit,
        offset=offset,
    )
    return Page[JobOut](
        items=[JobOut.model_validate(j) for j in rows], total=total, limit=limit, offset=offset
    )


@router.get(
    "/{job_id}",
    response_model=JobOut,
    responses={**_ERRORS, 404: {"model": ErrorResponse}},
    summary="Detalhes do job",
)
def get_job(job_id: uuid.UUID, principal: Reader, db: DbDep) -> JobOut:
    return JobOut.model_validate(service.get_job(db, principal, job_id))
