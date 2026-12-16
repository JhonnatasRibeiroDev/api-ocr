import pytest
from pydantic import ValidationError

from app import __version__
from app.core.config import Settings
from tests.conftest import make_settings


def test_secret_urls_never_appear_in_repr_or_str() -> None:
    settings = make_settings()
    rendered = repr(settings) + str(settings) + settings.model_dump_json()
    assert "s3cret-pw" not in rendered


def test_secret_urls_are_usable_when_explicitly_unwrapped() -> None:
    settings = make_settings()
    assert "s3cret-pw" in settings.database_url.get_secret_value()


def test_database_and_redis_urls_are_required_without_defaults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # O conftest define as duas variáveis para o import do Celery; aqui simulamos o ambiente vazio.
    monkeypatch.delenv("DATABASE_URL")
    monkeypatch.delenv("REDIS_URL")
    with pytest.raises(ValidationError) as exc:
        Settings(_env_file=None)
    missing = {error["loc"][0] for error in exc.value.errors()}
    assert {"database_url", "redis_url"} <= missing


def test_invalid_log_level_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make_settings(log_level="CHATTY")


def test_worker_defaults_match_the_12gb_memory_target() -> None:
    settings = make_settings()
    assert settings.celery_worker_concurrency == 1
    assert settings.celery_queue == "ocr"


def test_package_version_matches_pyproject() -> None:
    import tomllib
    from pathlib import Path

    pyproject = tomllib.loads((Path(__file__).parents[2] / "pyproject.toml").read_text())
    assert pyproject["project"]["version"] == __version__
