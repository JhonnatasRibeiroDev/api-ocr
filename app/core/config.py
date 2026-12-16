"""Configuração por ambiente (Pydantic Settings).

Os valores vêm de variáveis de ambiente; em desenvolvimento local também de um `.env`.
URLs de conexão carregam senhas, então ficam em `SecretStr` e nunca aparecem em `repr` ou logs.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["development", "test", "production"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
LogFormat = Literal["json", "console"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",  # o .env também guarda POSTGRES_*/REDIS_PASSWORD usados só pelo compose
    )

    service_name: str = "ocr-api"
    environment: Environment = "development"
    docs_enabled: bool = True

    log_level: LogLevel = "INFO"
    log_format: LogFormat = "json"

    # Obrigatórios, sem default: nunca embutir credenciais no código.
    database_url: SecretStr
    redis_url: SecretStr

    db_pool_size: int = Field(default=5, ge=1)
    db_max_overflow: int = Field(default=5, ge=0)
    db_connect_timeout_seconds: int = Field(default=3, ge=1)
    redis_socket_timeout_seconds: float = Field(default=2.0, gt=0)

    # Uma tarefa por worker limita RAM e evita concorrência entre motores na GPU.
    celery_queue: str = "ocr"
    celery_worker_concurrency: int = Field(default=1, ge=1, le=1)
    celery_result_ttl_seconds: int = Field(default=3600, ge=60)

    # Volume compartilhado entre API e worker (ver docs/adr/0007).
    storage_root: Path = Path("/data/storage")

    # --- Pipeline de extração (ver docs/adr/0011). Só o worker usa; vivem aqui porque o worker
    # --- carrega `Settings`, não `ApiSettings`.
    # Teto de memória virtual do subprocesso que abre o PDF. O PDFium é código nativo que lê
    # arquivo de terceiros: roda isolado, com limites, e uma falha derruba só aquela página.
    extractor_memory_limit_mb: int = Field(default=2048, ge=256)
    extractor_page_timeout_seconds: int = Field(default=30, ge=1)
    # Limite de texto lido por página: um PDF hostil poderia ter milhões de caracteres numa folha.
    extractor_max_page_chars: int = Field(default=400_000, ge=1_000)
    ocr_page_timeout_seconds: int = Field(default=120, ge=1, le=1800)
    ocr_device: Literal["cpu", "gpu"] = "cpu"
    ocr_max_render_pixels: int = Field(default=40_000_000, ge=1_000_000, le=100_000_000)
    # Abaixo do visibility_timeout do broker (3600 s): senão o job seria reentregue em execução.
    pipeline_timeout_seconds: int = Field(default=1800, ge=30, le=3000)


class ApiSettings(Settings):
    """Configuração do processo HTTP. O worker usa só `Settings`: não recebe o segredo do JWT."""

    # --- Autenticação (docs/adr/0006)
    jwt_secret: SecretStr = Field(min_length=32)
    access_token_ttl_minutes: int = Field(default=15, ge=1, le=120)
    refresh_token_ttl_days: int = Field(default=7, ge=1, le=90)
    # Seguro por padrão. Só desligue para HTTP local (http://127.0.0.1), nunca em produção.
    auth_cookie_secure: bool = True
    # Origens do frontend, separadas por vírgula.
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # --- Uploads
    max_upload_bytes: int = Field(default=50 * 1024 * 1024, ge=1024)
    max_batch_files: int = Field(default=10, ge=1, le=100)
    max_pdf_pages: int = Field(default=500, ge=1)
    max_page_pixels: int = Field(default=100_000_000, ge=10_000)
    inspector_timeout_seconds: int = Field(default=20, ge=1)
    inspector_memory_limit_mb: int = Field(default=1536, ge=256)

    # --- Rate limiting (requisições por minuto)
    rate_limit_enabled: bool = True
    rate_limit_default_per_minute: int = Field(default=120, ge=1)
    rate_limit_upload_per_minute: int = Field(default=30, ge=1)
    rate_limit_login_per_minute: int = Field(default=10, ge=1)

    idempotency_ttl_hours: int = Field(default=24, ge=1)

    @model_validator(mode="after")
    def _reject_example_secret_in_production(self) -> "ApiSettings":
        if self.environment == "production" and self.jwt_secret.get_secret_value().startswith(
            "change-me"
        ):
            raise ValueError("JWT_SECRET ainda é o valor de exemplo; gere outro (make env).")
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def max_request_bytes(self) -> int:
        """Teto do corpo de uma requisição de upload: todos os arquivos do lote mais o multipart."""
        return self.max_upload_bytes * self.max_batch_files + 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()  # campos obrigatórios (database_url, redis_url) vêm do ambiente


@lru_cache
def get_api_settings() -> ApiSettings:
    return ApiSettings()  # inclui jwt_secret, obrigatório
