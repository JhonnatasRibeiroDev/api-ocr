from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Request, Response, status

from app.api.deps import (
    DbDep,
    LimiterDep,
    SettingsDep,
    apply_rate_limit,
    authorize,
)
from app.core.config import ApiSettings
from app.core.errors import Unauthorized
from app.repositories import users
from app.schemas.auth import LoginRequest, LoginResponse, TokenResponse, UserOut
from app.schemas.common import ErrorResponse, OpenApiResponses
from app.security.principal import Principal
from app.security.tokens import hash_token
from app.services import auth as auth_service

router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE = "refresh_token"
REFRESH_COOKIE_PATH = "/api/v1/auth"
_AUTH_ERRORS: OpenApiResponses = {401: {"model": ErrorResponse}, 429: {"model": ErrorResponse}}


def _set_refresh_cookie(response: Response, settings: ApiSettings, token: str) -> None:
    response.set_cookie(
        REFRESH_COOKIE,
        token,
        max_age=settings.refresh_token_ttl_days * 86400,
        path=REFRESH_COOKIE_PATH,  # o navegador só o envia para /api/v1/auth/*
        httponly=True,  # inacessível a JavaScript: um XSS não o rouba
        secure=settings.auth_cookie_secure,
        samesite="strict",
    )
    response.headers["Cache-Control"] = "no-store"


def _clear_refresh_cookie(response: Response, settings: ApiSettings) -> None:
    response.delete_cookie(
        REFRESH_COOKIE,
        path=REFRESH_COOKIE_PATH,
        httponly=True,
        secure=settings.auth_cookie_secure,
        samesite="strict",
    )


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post(
    "/login",
    response_model=LoginResponse,
    responses=_AUTH_ERRORS,
    summary="Login",
    description=(
        "Devolve o access token (JWT, em memória no cliente) "
        "e define o refresh token em cookie HttpOnly."
    ),
)
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: DbDep,
    settings: SettingsDep,
    limiter: LimiterDep,
) -> LoginResponse:
    # Duas cotas: por IP (varredura de várias contas) e por e-mail (força bruta numa conta).
    # Atrás do proxy do Docker o IP pode ser compartilhado; por isso a cota por IP é folgada.
    ip_limit = settings.rate_limit_login_per_minute * 5
    apply_rate_limit(response, limiter.hit(f"login:ip:{_client_ip(request)}", ip_limit))
    email_key = hash_token(body.email.lower())
    apply_rate_limit(
        response, limiter.hit(f"login:email:{email_key}", settings.rate_limit_login_per_minute)
    )

    user = auth_service.authenticate(db, body.email, body.password)
    access, expires_in, refresh = auth_service.start_session(db, settings, user)
    _set_refresh_cookie(response, settings, refresh)
    return LoginResponse(
        access_token=access, expires_in=expires_in, user=UserOut.model_validate(user)
    )


@router.post(
    "/refresh",
    response_model=TokenResponse,
    responses=_AUTH_ERRORS,
    summary="Renova o access token",
    description="Lê o refresh token do cookie, o rotaciona e devolve um novo access token.",
)
def refresh(
    request: Request,
    response: Response,
    db: DbDep,
    settings: SettingsDep,
    limiter: LimiterDep,
    refresh_token: Annotated[str | None, Cookie()] = None,
) -> TokenResponse:
    apply_rate_limit(
        response,
        limiter.hit(f"refresh:ip:{_client_ip(request)}", settings.rate_limit_login_per_minute * 5),
    )
    if not refresh_token:
        raise Unauthorized("Sessão inválida.", code="invalid_refresh_token")
    _user, access, expires_in, new_refresh = auth_service.rotate_session(
        db, settings, refresh_token
    )
    _set_refresh_cookie(response, settings, new_refresh)
    return TokenResponse(access_token=access, expires_in=expires_in)


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Encerra a sessão",
    description="Revoga a família do refresh token e limpa o cookie. Idempotente.",
)
def logout(
    response: Response,
    db: DbDep,
    settings: SettingsDep,
    refresh_token: Annotated[str | None, Cookie()] = None,
) -> Response:
    auth_service.end_session(db, refresh_token)
    reply = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_refresh_cookie(reply, settings)
    return reply


@router.get(
    "/me",
    response_model=UserOut,
    responses={401: {"model": ErrorResponse}, 429: {"model": ErrorResponse}},
    summary="Usuário autenticado",
)
def me(principal: Annotated[Principal, Depends(authorize())], db: DbDep) -> UserOut:
    user = users.get(db, principal.user_id)
    if user is None:  # a conta sumiu entre a autenticação e aqui
        raise Unauthorized("Token inválido ou expirado.", code="invalid_token")
    return UserOut.model_validate(user)
