from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.repositories.source import SourceRepository
from app.schemas.envelope import ItemsEnvelope
from app.schemas.source import SourceStatusOut
from app.services.source import SourceService

router = APIRouter(prefix="/sources", tags=["sources"])


@router.get("/status", response_model=ItemsEnvelope[SourceStatusOut])
def source_status(db: Annotated[Session, Depends(get_db)], source_code: str | None = None):
    return ItemsEnvelope(items=SourceService(SourceRepository(db)).status(source_code))
