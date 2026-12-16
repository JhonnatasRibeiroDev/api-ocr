from typing import Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """Liveness: o processo está de pé. Não consulta dependências."""

    status: Literal["ok"] = "ok"
    service: str
    version: str


class DependencyCheck(BaseModel):
    status: Literal["up", "down"]
    latency_ms: float = Field(description="Tempo da checagem, em milissegundos.")
    error: str | None = Field(
        default=None,
        description="Tipo do erro, sem detalhes de conexão. Detalhes ficam só nos logs.",
    )


class ReadinessResponse(BaseModel):
    """Readiness: a API consegue atender tráfego (Postgres e Redis respondem)."""

    status: Literal["ready", "not_ready"]
    checks: dict[str, DependencyCheck]
