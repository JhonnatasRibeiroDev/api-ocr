import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import DbDep, authorize
from app.domain.users import Scope
from app.repositories import users as users_repo
from app.schemas.auth import UserCreate, UserOut, UserUpdate
from app.schemas.common import ErrorResponse, OpenApiResponses, Page
from app.security.principal import Principal
from app.services import accounts

router = APIRouter(prefix="/users", tags=["users"])
_ERRORS: OpenApiResponses = {
    401: {"model": ErrorResponse},
    403: {"model": ErrorResponse},
    429: {"model": ErrorResponse},
}

AdminDep = Annotated[Principal, Depends(authorize(Scope.ADMIN))]


@router.post(
    "",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
    responses={**_ERRORS, 409: {"model": ErrorResponse}},
    summary="Cria usuário (administrador)",
)
def create_user(body: UserCreate, admin: AdminDep, db: DbDep) -> UserOut:
    user = accounts.create_user(
        db, email=body.email, password=body.password, role=body.role, actor_id=admin.user_id
    )
    return UserOut.model_validate(user)


@router.get(
    "", response_model=Page[UserOut], responses=_ERRORS, summary="Lista usuários (administrador)"
)
def list_users(
    _admin: AdminDep,
    db: DbDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
) -> Page[UserOut]:
    rows, total = users_repo.list_page(db, limit=limit, offset=offset)
    return Page[UserOut](
        items=[UserOut.model_validate(u) for u in rows], total=total, limit=limit, offset=offset
    )


@router.patch(
    "/{user_id}",
    response_model=UserOut,
    responses={**_ERRORS, 404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
    summary="Ativa, desativa ou muda o papel de um usuário (administrador)",
)
def update_user(user_id: uuid.UUID, body: UserUpdate, admin: AdminDep, db: DbDep) -> UserOut:
    user = accounts.update_user(
        db, target_id=user_id, actor=admin, is_active=body.is_active, role=body.role
    )
    return UserOut.model_validate(user)
