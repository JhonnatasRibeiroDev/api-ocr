"""O comando que cria o primeiro administrador, executado como no container."""

import os
import subprocess
import sys

import pytest
from sqlalchemy import text

from tests.integration.conftest import PASSWORD, ROOT, Api


def run_cli(api: Api, *args: str, stdin: str = PASSWORD + "\n") -> subprocess.CompletedProcess[str]:
    env = {
        **os.environ,
        "DATABASE_URL": api.engine.url.render_as_string(hide_password=False),
        "REDIS_URL": api.settings.redis_url.get_secret_value(),
        "PYTHONPATH": str(ROOT),
        "LOG_FORMAT": "json",
    }
    env.pop("JWT_SECRET", None)  # o CLI não precisa do segredo do JWT
    return subprocess.run(  # noqa: S603  # comando fixo, argumentos do próprio teste
        [sys.executable, "-m", "app.cli", *args],
        input=stdin,
        capture_output=True,
        text=True,
        env=env,
        cwd=ROOT,
        timeout=60,
        check=False,
    )


def user_count(api: Api) -> int:
    with api.sessions() as session:
        return int(session.execute(text("SELECT count(*) FROM users")).scalar_one())


def test_creates_an_admin_who_can_log_in_and_use_admin_routes(api: Api) -> None:
    result = run_cli(api, "create-user", "--email", "Admin@Example.com", "--role", "admin",
                     "--password-stdin")  # fmt: skip
    assert result.returncode == 0, result.stderr
    assert "admin@example.com (admin)" in result.stdout

    login = api.login("admin@example.com")
    assert login.status_code == 200
    token = login.json()["access_token"]
    listing = api.client.get("/api/v1/users", headers={"Authorization": f"Bearer {token}"})
    assert listing.status_code == 200
    assert listing.json()["total"] == 1


def test_the_password_never_appears_in_the_output(api: Api) -> None:
    result = run_cli(api, "create-user", "--email", "a@example.com", "--password-stdin")
    assert result.returncode == 0
    assert PASSWORD not in result.stdout + result.stderr


def test_a_duplicate_email_fails_with_a_clear_message(api: Api) -> None:
    api.create_user("ana@example.com")
    result = run_cli(api, "create-user", "--email", "ana@example.com", "--password-stdin")
    assert result.returncode == 1
    assert "Já existe" in result.stderr
    assert user_count(api) == 1


@pytest.mark.parametrize(
    ("args", "stdin"),
    [
        (["--email", "a@example.com", "--password-stdin"], "curta\n"),
        (["--email", "nao-e-email", "--password-stdin"], PASSWORD + "\n"),
        (["--email", "a@example.com", "--password-stdin"], "\n"),
    ],
    ids=["short-password", "bad-email", "empty-password"],
)
def test_invalid_input_is_rejected_and_creates_nobody(
    api: Api, args: list[str], stdin: str
) -> None:
    result = run_cli(api, "create-user", *args, stdin=stdin)
    assert result.returncode == 2
    assert "Dado inválido" in result.stderr
    assert user_count(api) == 0


def test_the_password_cannot_be_passed_as_an_argument(api: Api) -> None:
    """Um argumento apareceria em `ps` e no histórico do shell."""
    result = run_cli(api, "create-user", "--email", "a@example.com", "--password", "segredo-123456")
    assert result.returncode == 2
    assert "unrecognized arguments" in result.stderr
    assert user_count(api) == 0


def test_an_unknown_role_is_refused(api: Api) -> None:
    result = run_cli(api, "create-user", "--email", "a@example.com", "--role", "root",
                     "--password-stdin")  # fmt: skip
    assert result.returncode == 2
    assert user_count(api) == 0
