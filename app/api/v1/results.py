import uuid
from collections.abc import Callable, Iterator
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.deps import DbDep, authorize
from app.domain.results import PageResult
from app.domain.users import Scope
from app.pipeline.exporters.json_export import stream_result
from app.pipeline.exporters.txt import export_txt
from app.repositories import page_results
from app.schemas.common import ErrorResponse, OpenApiResponses
from app.schemas.results import DocumentResult, PagesOut
from app.security.principal import Principal
from app.services import results as service

router = APIRouter(prefix="/documents", tags=["results"])

Reader = Annotated[Principal, Depends(authorize(Scope.DOCUMENTS_READ))]

_ERRORS: OpenApiResponses = {
    401: {"model": ErrorResponse},
    403: {"model": ErrorResponse},
    404: {"model": ErrorResponse},
    409: {
        "model": ErrorResponse,
        "description": "Ainda sem resultado: em processamento, falhou ou foi cancelado "
        "(veja `code`: result_not_ready, processing_failed, processing_cancelled).",
    },
    429: {"model": ErrorResponse, "description": "Rate limit excedido. Veja Retry-After."},
}

# O conteúdo vem de um arquivo de terceiros: nunca deve ser interpretado pelo navegador.
_SAFE_HEADERS = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}
_WORDS = Query(description="Inclui as palavras de cada linha, com suas coordenadas.")


def _stream(request: Request, produce: Callable[[Session], Iterator[bytes]]) -> Iterator[bytes]:
    """Percorre o resultado numa sessão própria.

    A sessão da requisição pode fechar antes de o corpo terminar de ser enviado; esta vive o
    tempo do envio e lê aos poucos, então um documento grande não ocupa a memória da API.
    """
    with request.app.state.session_factory() as session:
        yield from produce(session)


@router.get(
    "/{document_id}/pages",
    response_model=PagesOut,
    responses=_ERRORS,
    summary="Páginas do resultado",
    description=(
        "Uma linha por página processada: classificação (digital, scanned, mixed, empty, "
        "unknown), estado, quantidade de texto e blocos e regiões que precisam de OCR."
    ),
)
def list_pages(document_id: uuid.UUID, principal: Reader, db: DbDep) -> PagesOut:
    ready = service.resolve(db, principal, document_id)
    return service.list_pages(db, ready)


@router.get(
    "/{document_id}/pages/{page}",
    response_model=PageResult,
    responses=_ERRORS,
    summary="Uma página do resultado",
    description=(
        "Texto, blocos com coordenadas (`bbox` em `unit`, origem no canto superior esquerdo da "
        "página como exibida) e sinais da classificação."
    ),
)
def get_page(
    document_id: uuid.UUID,
    page: Annotated[int, Path(ge=1, le=100_000, description="Número da página, a partir de 1.")],
    principal: Reader,
    db: DbDep,
) -> PageResult:
    ready = service.resolve(db, principal, document_id)
    return service.get_page(db, ready, page)


@router.get(
    "/{document_id}/text",
    responses={
        200: {
            "content": {"text/plain": {}},
            "description": (
                "Texto das páginas, separadas por quebra de página (`\\f`). Páginas cujo "
                "conteúdo está em imagens trazem só o texto digital: veja `X-Result-Complete` "
                "e `X-Pages-Needing-OCR`."
            ),
        },
        **_ERRORS,
    },
    summary="Texto do documento",
)
def get_text(
    document_id: uuid.UUID, principal: Reader, db: DbDep, request: Request
) -> StreamingResponse:
    ready = service.resolve(db, principal, document_id)
    summary = service.build_header(db, ready).summary
    job_id = ready.job.id

    def produce(session: Session) -> Iterator[bytes]:
        for chunk in export_txt(page_results.iter_texts(session, job_id)):
            yield chunk.encode()

    headers = {**_SAFE_HEADERS, "X-Result-Complete": str(summary.complete).lower()}
    if summary.pages_needing_ocr:
        headers["X-Pages-Needing-OCR"] = ",".join(str(p) for p in summary.pages_needing_ocr)
    return StreamingResponse(
        _stream(request, produce), media_type="text/plain; charset=utf-8", headers=headers
    )


@router.get(
    "/{document_id}/json",
    responses={
        200: {"model": DocumentResult, "description": "Resultado completo no modelo canônico."},
        **_ERRORS,
    },
    summary="Resultado completo em JSON",
)
def get_json(
    document_id: uuid.UUID,
    principal: Reader,
    db: DbDep,
    request: Request,
    include_words: Annotated[bool, _WORDS] = True,
) -> StreamingResponse:
    ready = service.resolve(db, principal, document_id)
    header = service.build_header(db, ready)
    job_id = ready.job.id

    def produce(session: Session) -> Iterator[bytes]:
        yield from stream_result(
            header, page_results.iter_results(session, job_id), include_words=include_words
        )

    return StreamingResponse(
        _stream(request, produce), media_type="application/json", headers=_SAFE_HEADERS
    )
