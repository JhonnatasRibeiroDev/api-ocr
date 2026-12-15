import hashlib
import secrets
from typing import Annotated

from fastapi import Header, HTTPException

from app.core.config import settings


def require_admin(x_api_key: Annotated[str | None, Header()] = None) -> None:
    candidate = hashlib.sha256((x_api_key or "").encode()).hexdigest()
    configured = [key.strip() for key in settings.ADMIN_API_KEY_HASHES.split(",") if key.strip()]
    matches = [secrets.compare_digest(candidate, key) for key in configured]
    if not x_api_key or not any(matches):
        raise HTTPException(status_code=401, detail="Credenciais inválidas")
