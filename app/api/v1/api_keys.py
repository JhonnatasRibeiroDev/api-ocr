import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from app.api.deps import DbDep, authorize
from app.domain.users import Scope
from app.repositories import api_keys as keys_repo
from app.schemas.api_keys import ApiKeyCreate, ApiKeyCreated, ApiKeyOut
from app.schemas.common import ErrorResponse, OpenApiResponses
from app.security.principal import Principal
from app.services import accounts

router = APIRouter(prefix="/api-keys", tags=["api-keys"])
_ERRORS: OpenApiResponses = {
    401: {"model": ErrorResponse},
    403: {"model": ErrorResponse},
    429: {"model": ErrorResponse},
}

# Só uma pessoa autenticada por login gerencia chaves: uma API Key nunca recebe este escopo.
ManagerDep = Annotated[Principal, Depends(authorize(Scope.API_KEYS_MANAGE))]


@router.post(
    "",
    response_model=ApiKeyCreated,
    status_code=status.HTTP_201_CREATED,
    responses=_ERRORS,
    summary="Cria uma API Key",
    description=(
        "A chave completa aparece só nesta resposta. Guarde-a: ela não pode ser recuperada."
    ),
)
def create_api_key(
    body: ApiKeyCreate, principal: ManagerDep, db: DbDep, response: Response
) -> ApiKeyCreated:
    key, secret = accounts.create_api_key(db, principal, body)
    response.headers["Cache-Control"] = "no-store"
    return ApiKeyCreated(**ApiKeyOut.model_validate(key).model_dump(), key=secret)


@router.get("", response_model=list[ApiKeyOut], responses=_ERRORS, summary="Lista as suas API Keys")
def list_api_keys(principal: ManagerDep, db: DbDep) -> list[ApiKeyOut]:
    return [ApiKeyOut.model_validate(k) for k in keys_repo.list_for_owner(db, principal.user_id)]


@router.delete(
    "/{key_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={**_ERRORS, 404: {"model": ErrorResponse}},
    summary="Revoga uma API Key",
)
def revoke_api_key(key_id: uuid.UUID, principal: ManagerDep, db: DbDep) -> None:
    accounts.revoke_api_key(db, principal, key_id)
