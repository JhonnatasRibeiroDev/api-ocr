from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text

ROOT = Path(__file__).parents[2]


@pytest.fixture
def alembic_cfg(postgres_url: str) -> Config:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", postgres_url.replace("%", "%%"))
    return cfg


def _current_version(url: str) -> str | None:
    engine = create_engine(url)
    try:
        with engine.connect() as conn:
            exists = conn.execute(text("SELECT to_regclass('public.alembic_version')")).scalar()
            if exists is None:
                return None
            return conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
    finally:
        engine.dispose()


def test_upgrade_head_downgrade_base_and_upgrade_again(
    alembic_cfg: Config, postgres_url: str
) -> None:
    head = ScriptDirectory.from_config(alembic_cfg).get_current_head()
    assert head is not None

    command.upgrade(alembic_cfg, "head")
    assert _current_version(postgres_url) == head

    command.downgrade(alembic_cfg, "base")
    assert _current_version(postgres_url) in (None,)

    command.upgrade(alembic_cfg, "head")
    assert _current_version(postgres_url) == head


def test_there_is_a_single_linear_history() -> None:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    assert len(ScriptDirectory.from_config(cfg).get_heads()) == 1


def test_models_and_migrations_are_in_sync(alembic_cfg: Config) -> None:
    """Falha se um modelo mudou sem a migration correspondente (autogenerate pegaria diferença)."""
    command.upgrade(alembic_cfg, "head")
    command.check(alembic_cfg)
