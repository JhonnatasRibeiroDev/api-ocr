import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domain.users import API_KEY_SCOPES, Scope


class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    scopes: list[Scope] = Field(min_length=1)
    expires_in_days: int | None = Field(default=None, ge=1, le=365)

    @field_validator("scopes")
    @classmethod
    def _only_api_key_scopes(cls, value: list[Scope]) -> list[Scope]:
        forbidden = [s.value for s in value if s not in API_KEY_SCOPES]
        if forbidden:
            allowed = ", ".join(sorted(s.value for s in API_KEY_SCOPES))
            raise ValueError(f"escopos não permitidos para API Keys: {forbidden}. Use: {allowed}")
        return sorted(set(value), key=lambda s: s.value)


class ApiKeyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    prefix: str
    scopes: list[str]
    created_at: datetime
    expires_at: datetime | None
    revoked_at: datetime | None
    last_used_at: datetime | None


class ApiKeyCreated(ApiKeyOut):
    key: str = Field(
        description="A chave completa. Exibida apenas nesta resposta; não é recuperável."
    )
