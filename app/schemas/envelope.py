from datetime import datetime, timezone
from typing import Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class Envelope(BaseModel, Generic[T]):
    success: bool = True
    data: T | None = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ItemsEnvelope(BaseModel, Generic[T]):
    success: bool = True
    items: list[T]
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class PaginationMeta(BaseModel):
    page: int
    limit: int
    total: int
    pages: int


class PaginatedEnvelope(ItemsEnvelope[T], Generic[T]):
    meta: PaginationMeta


class ErrorDetail(BaseModel):
    message: str
    field: str | None = None
    code: str | None = None


class ErrorEnvelope(BaseModel):
    success: bool = False
    message: str
    errors: list[ErrorDetail]
    trace_id: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


def paginated_response(items: list[T], page: int, limit: int, total: int) -> PaginatedEnvelope[T]:
    return PaginatedEnvelope(
        items=items,
        meta=PaginationMeta(
            page=page,
            limit=limit,
            total=total,
            pages=(total + limit - 1) // limit,
        ),
    )
