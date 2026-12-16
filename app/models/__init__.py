"""Modelos SQLAlchemy.

Todo modelo novo deve ser importado aqui para que o Alembic o enxergue no autogenerate.
"""

from app.models.api_key import ApiKey
from app.models.base import Base
from app.models.document import Document
from app.models.idempotency import IdempotencyKey
from app.models.job import Job
from app.models.page_result import PageRecord
from app.models.refresh_token import RefreshToken
from app.models.user import User

__all__ = [
    "ApiKey",
    "Base",
    "Document",
    "IdempotencyKey",
    "Job",
    "PageRecord",
    "RefreshToken",
    "User",
]
