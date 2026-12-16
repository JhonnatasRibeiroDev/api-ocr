import uuid
from collections.abc import Iterator
from datetime import datetime
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Header, Query, Request, Response, UploadFile
from fastapi.responses import JSONResponse, StreamingResponse

from app.api.deps import (
    CeleryDep,
    DbDep,
    SettingsDep,
    StorageDep,
    UploadLimitDep,
    authorize,
)
from app.core.errors import (
    ApiError,
    NotFound,
    PayloadTooLarge,
    ServiceUnavailable,
    Unprocessable,
)
from app.domain.jobs import JobStatus
from app.domain.users import Scope
from app.repositories import documents as documents_repo
from app.repositories import jobs as jobs_repo
from app.schemas.common import ErrorResponse, OpenApiResponses, Page
from app.schemas.documents import (
    OPTION_FIELDS,
    BatchItem,
    BatchItemError,
    BatchResponse,
    DocumentOut,
    DocumentSort,
    DocumentStatusOut,
    JobOut,
    ProcessingOptions,
    ProcessingOptionsForm,
    UploadResponse,
)
from app.security.principal import Principal
from app.services import documents as service
from app.storage.base import ObjectNotFoundError, TooLargeError

router = APIRouter(prefix="/documents", tags=["documents"])

_ERRORS: OpenApiResponses = {
    401: {"model": ErrorResponse},
    403: {"model": ErrorResponse},
    429: {"model": ErrorResponse, "description": "Rate limit excedido. Veja Retry-After."},
}
_UPLOAD_ERRORS: OpenApiResponses = {
    **_ERRORS,
    413: {"model": ErrorResponse},
    415: {"model": ErrorResponse},
    422: {"model": ErrorResponse},
    503: {"model": ErrorResponse},
}

Reader = Annotated[Principal, Depends(authorize(Scope.DOCUMENTS_READ))]
Writer = Annotated[Principal, Depends(authorize(Scope.DOCUMENTS_WRITE))]
IdempotencyHeader = Annotated[
    str | None,
    Header(description="Repetir o mesmo pedido com a mesma chave devolve o resultado original."),
]


_FILE_FIELDS = frozenset({"file", "files"})


async def reject_unknown_form_fields(request: Request) -> None:
    """Um campo desconhecido (ex.: `lenguage=por`) é erro, não um padrão silencioso.

    Sem isso o OCR rodaria no idioma errado sem aviso. O FastAPI já leu o formulário antes de
    resolver as dependências, então `request.form()` devolve o resultado em cache.
    """
    form = await request.form()
    unknown = sorted(set(form.keys()) - OPTION_FIELDS - _FILE_FIELDS)
    if unknown:
        raise Unprocessable(
            f"Campos desconhecidos: {', '.join(unknown)}. "
            f"Aceitos: {', '.join(sorted(OPTION_FIELDS))}.",
            code="unknown_form_field",
        )


def _request_id(request: Request) -> str | None:
    value = request.scope.get("state", {}).get("request_id")
    return value if isinstance(value, str) else None


def _ingest_one(
    *,
    upload: UploadFile,
    options: ProcessingOptions,
    request: Request,
    db: DbDep,
    storage: StorageDep,
    celery: CeleryDep,
    settings: SettingsDep,
    principal: Principal,
    idempotency_key: str | None,
) -> service.IngestOutcome:
    try:
        staged = storage.stage(upload.file, settings.max_upload_bytes)
    except TooLargeError:
        raise PayloadTooLarge(
            f"O arquivo excede o limite de {settings.max_upload_bytes} bytes.",
            code="file_too_large",
        ) from None
    try:
        if staged.size == 0:
            raise Unprocessable("O arquivo está vazio.", code="empty_file")
        return service.ingest(
            session=db,
            storage=storage,
            celery=celery,
            settings=settings,
            principal=principal,
            staged=staged,
            filename=upload.filename,
            content_type=upload.content_type,
            options=options,
            idempotency_key=idempotency_key,
            request_id=_request_id(request),
        )
    finally:
        storage.discard(staged)  # no-op se o arquivo foi publicado


@router.post(
    "",
    response_model=UploadResponse,
    status_code=202,
    dependencies=[Depends(reject_unknown_form_fields)],
    responses={
        200: {"model": UploadResponse, "description": "Conteúdo já existente; nenhum job novo."},
        **_UPLOAD_ERRORS,
    },
    summary="Envia um documento",
    description=(
        "Valida (assinatura, tamanho, páginas, dimensões), armazena e enfileira o processamento. "
        "Responde **202** com o job criado; acompanhe por `GET /documents/{id}/status`. "
        "Conteúdo idêntico (SHA-256) ao de um documento seu devolve **200** com `duplicate: true`. "
        "Nesta versão o job executa apenas a verificação de integridade do arquivo armazenado; "
        "a extração de texto entra nas próximas fases."
    ),
)
def upload_document(
    request: Request,
    response: Response,
    file: Annotated[UploadFile, File(description="PDF, PNG, JPEG ou TIFF.")],
    options: Annotated[ProcessingOptionsForm, Form()],
    principal: Writer,
    _rate: UploadLimitDep,
    db: DbDep,
    storage: StorageDep,
    celery: CeleryDep,
    settings: SettingsDep,
    idempotency_key: IdempotencyHeader = None,
) -> UploadResponse:
    outcome = _ingest_one(
        upload=file,
        options=options,
        request=request,
        db=db,
        storage=storage,
        celery=celery,
        settings=settings,
        principal=principal,
        idempotency_key=idempotency_key,
    )
    if outcome.duplicate:
        response.status_code = 200
    if outcome.replayed:
        response.headers["Idempotent-Replayed"] = "true"
    response.headers["Location"] = f"/api/v1/documents/{outcome.document.id}"
    return UploadResponse(
        document=DocumentOut.model_validate(outcome.document),
        job=JobOut.model_validate(outcome.job),
        duplicate=outcome.duplicate,
    )


@router.post(
    "/batch",
    response_model=BatchResponse,
    status_code=202,
    dependencies=[Depends(reject_unknown_form_fields)],
    responses={200: {"model": BatchResponse}, **_UPLOAD_ERRORS},
    summary="Envia vários documentos",
    description=(
        "Cada arquivo é validado e aceito de forma independente. **202** se algum foi aceito, "
        "**200** se todos eram duplicados, **422** (ou **503**) se nenhum foi aceito. "
        "O resultado de cada arquivo está em `items`."
    ),
)
def upload_batch(
    request: Request,
    files: Annotated[list[UploadFile], File(description="Até MAX_BATCH_FILES arquivos.")],
    options: Annotated[ProcessingOptionsForm, Form()],
    principal: Writer,
    _rate: UploadLimitDep,
    db: DbDep,
    storage: StorageDep,
    celery: CeleryDep,
    settings: SettingsDep,
) -> Response:
    if not files:
        raise Unprocessable("Nenhum arquivo enviado.", code="no_files")
    if len(files) > settings.max_batch_files:
        raise Unprocessable(
            f"O lote aceita no máximo {settings.max_batch_files} arquivos.", code="too_many_files"
        )

    items: list[BatchItem] = []
    worst_error = 0
    for upload in files:
        name = upload.filename or "documento"
        try:
            outcome = _ingest_one(
                upload=upload,
                options=options,
                request=request,
                db=db,
                storage=storage,
                celery=celery,
                settings=settings,
                principal=principal,
                idempotency_key=None,
            )
        except ApiError as error:
            worst_error = max(worst_error, error.status_code)
            items.append(
                BatchItem(
                    filename=name,
                    outcome="rejected",
                    error=BatchItemError(code=error.code, detail=error.detail),
                )
            )
            continue
        items.append(
            BatchItem(
                filename=name,
                outcome="duplicate" if outcome.duplicate else "accepted",
                document=DocumentOut.model_validate(outcome.document),
                job=JobOut.model_validate(outcome.job),
            )
        )

    accepted = sum(i.outcome == "accepted" for i in items)
    duplicates = sum(i.outcome == "duplicate" for i in items)
    body = BatchResponse(
        items=items,
        accepted=accepted,
        duplicates=duplicates,
        rejected=len(items) - accepted - duplicates,
    )
    if accepted:
        status_code = 202
    elif duplicates and not body.rejected:
        status_code = 200
    else:
        status_code = ServiceUnavailable.status_code if worst_error == 503 else 422
    return JSONResponse(status_code=status_code, content=body.model_dump(mode="json"))


@router.get(
    "",
    response_model=Page[DocumentOut],
    responses=_ERRORS,
    summary="Lista documentos",
    description="Usuários veem só os próprios documentos; administradores veem todos.",
)
def list_documents(
    principal: Reader,
    db: DbDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
    status: Annotated[
        JobStatus | None, Query(description="Filtra pelo estado do processamento.")
    ] = None,
    q: Annotated[str | None, Query(max_length=100, description="Busca no nome do arquivo.")] = None,
    created_from: datetime | None = None,
    created_to: datetime | None = None,
    sha256: Annotated[str | None, Query(pattern=r"^[A-Fa-f0-9]{64}$")] = None,
    sort: DocumentSort = "-created_at",
) -> Page[DocumentOut]:
    rows, total = documents_repo.list_page(
        db,
        owner_id=principal.owner_filter,
        status=status,
        q=q,
        created_from=created_from,
        created_to=created_to,
        sha256=sha256,
        sort=sort,
        limit=limit,
        offset=offset,
    )
    return Page[DocumentOut](
        items=[DocumentOut.model_validate(d) for d in rows], total=total, limit=limit, offset=offset
    )


@router.get(
    "/{document_id}",
    response_model=DocumentOut,
    responses={**_ERRORS, 404: {"model": ErrorResponse}},
    summary="Detalhes do documento",
)
def get_document(document_id: uuid.UUID, principal: Reader, db: DbDep) -> DocumentOut:
    return DocumentOut.model_validate(service.get_document(db, principal, document_id))


@router.get(
    "/{document_id}/status",
    response_model=DocumentStatusOut,
    responses={**_ERRORS, 404: {"model": ErrorResponse}},
    summary="Estado do processamento",
)
def get_document_status(document_id: uuid.UUID, principal: Reader, db: DbDep) -> DocumentStatusOut:
    document = service.get_document(db, principal, document_id)
    job = jobs_repo.latest_for_document(db, document.id)
    return DocumentStatusOut(
        document_id=document.id,
        status=document.status,
        updated_at=document.updated_at,
        job=JobOut.model_validate(job) if job else None,
    )


_UNSAFE_IN_QUOTED = frozenset({'"', "\\", ";"})


def _content_disposition(filename: str) -> str:
    fallback = "".join(
        c for c in filename.encode("ascii", "ignore").decode() if c not in _UNSAFE_IN_QUOTED
    )
    return f"attachment; filename=\"{fallback or 'documento'}\"; filename*=UTF-8''{quote(filename)}"


@router.get(
    "/{document_id}/original",
    responses={
        200: {
            "content": {"application/pdf": {}, "image/png": {}, "image/jpeg": {}, "image/tiff": {}}
        },
        **_ERRORS,
        404: {"model": ErrorResponse},
    },
    summary="Baixa o arquivo original",
)
def download_original(
    document_id: uuid.UUID, principal: Reader, db: DbDep, storage: StorageDep
) -> StreamingResponse:
    document = service.get_document(db, principal, document_id)
    try:
        chunks = storage.iter_chunks(document.storage_key)
        first = next(chunks, b"")  # abre o arquivo agora, para um 404 limpo se ele sumiu
    except ObjectNotFoundError:
        raise NotFound(
            "O arquivo original não está mais disponível.", code="original_not_found"
        ) from None

    def body() -> Iterator[bytes]:
        yield first
        yield from chunks

    return StreamingResponse(
        body(),
        media_type=document.content_type,  # o tipo detectado, nunca o que o cliente declarou
        headers={
            "Content-Length": str(document.size_bytes),
            "Content-Disposition": _content_disposition(document.filename),
            # O arquivo é de terceiros: o navegador não deve interpretá-lo nem executá-lo.
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "Cache-Control": "private, no-store",
        },
    )


@router.delete(
    "/{document_id}",
    status_code=204,
    responses={**_ERRORS, 404: {"model": ErrorResponse}},
    summary="Exclui o documento",
    description=(
        "Apaga o original, os jobs e os dados derivados imediatamente, sem esperar a retenção."
    ),
)
def delete_document(
    document_id: uuid.UUID, principal: Writer, db: DbDep, storage: StorageDep
) -> None:
    service.delete_document(db, storage, principal, document_id)


@router.post(
    "/{document_id}/cancel",
    response_model=JobOut,
    responses={**_ERRORS, 404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
    summary="Cancela o processamento",
    description=(
        "409 se o job já terminou. Um job em execução é marcado como cancelado "
        "e seu resultado é descartado."
    ),
)
def cancel_document(document_id: uuid.UUID, principal: Writer, db: DbDep) -> JobOut:
    return JobOut.model_validate(service.cancel_document(db, principal, document_id))
