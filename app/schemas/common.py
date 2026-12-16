from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")

# Tipo do `responses=` do FastAPI. Sem anotar, o mypy infere dict[int, ...] e rejeita (invariância).
type OpenApiResponses = dict[int | str, dict[str, Any]]


class FieldError(BaseModel):
    loc: list[str | int] = Field(description="Onde está o problema, ex.: ['body', 'dpi'].")
    msg: str
    type: str


class ErrorResponse(BaseModel):
    detail: str
    code: str = Field(description="Código estável para clientes de máquina.")
    request_id: str | None = None
    errors: list[FieldError] | None = Field(
        default=None, description="Presente nos erros de validação (`validation_error`)."
    )


class Page(BaseModel, Generic[T]):  # noqa: UP046  (Pydantic gera o schema melhor assim)
    items: list[T]
    total: int = Field(description="Total de itens que casam com os filtros.")
    limit: int
    offset: int
