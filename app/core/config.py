from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    PROJECT_NAME: str = "Argos API"
    ENVIRONMENT: str = "development"
    DATABASE_URL: str = "postgresql+psycopg://argos:argos@localhost:55432/argos"
    REDIS_URL: str = "redis://localhost:56379/0"
    BRONZE_STORAGE_PATH: str = "/var/lib/argos/bronze"
    COLLECTOR_ENABLED: bool = False
    COLLECTOR_SCHEDULE_ENABLED: bool = False
    COLLECTOR_BACKFILL_ENABLED: bool = False
    COLLECTOR_RECONCILE_ENABLED: bool = False
    COLLECTOR_REVALIDATE_ENABLED: bool = False
    COLLECTOR_BACKFILL_PAGE_SIZE: int = 500
    COLLECTOR_BACKFILL_BATCH_SIZE: int = 50
    LOG_LEVEL: str = "INFO"
    PORTAL_USER_AGENT: str = "ArgosBot/0.1 (+mailto:jhonnatas.ribeiro@heydev.com.br)"
    METRICS_ALLOWED_CIDRS: list[str] = ["127.0.0.0/8", "::1/128"]
    ADMIN_API_KEY_HASHES: str = ""
    BACKEND_CORS_ORIGINS: list[str] = ["http://localhost:5173"]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
