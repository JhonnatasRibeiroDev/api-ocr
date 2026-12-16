"""Comandos administrativos.

    python -m app.cli create-user --email admin@exemplo.com --role admin

A senha NUNCA vem por argumento (apareceria em `ps` e no histórico do shell): é lida de um prompt
oculto ou, para automação, da entrada padrão com --password-stdin.
"""

import argparse
import getpass
import sys

from pydantic import ValidationError

from app.core.config import get_settings
from app.core.database import build_engine, build_session_factory
from app.core.errors import ApiError
from app.domain.users import UserRole
from app.schemas.auth import UserCreate
from app.services import accounts


def _read_password(from_stdin: bool) -> str:
    if from_stdin:
        return sys.stdin.readline().rstrip("\r\n")
    first = getpass.getpass("Senha: ")
    if getpass.getpass("Repita a senha: ") != first:
        raise SystemExit("As senhas não conferem.")
    return first


def create_user(args: argparse.Namespace) -> int:
    password = _read_password(args.password_stdin)
    try:
        payload = UserCreate(email=args.email, password=password, role=UserRole(args.role))
    except ValidationError as exc:
        for error in exc.errors():
            print(f"Dado inválido em {error['loc'][0]}: {error['msg']}", file=sys.stderr)  # noqa: T201
        return 2

    engine = build_engine(get_settings())
    try:
        with build_session_factory(engine)() as session:
            user = accounts.create_user(
                session,
                email=payload.email,
                password=payload.password,
                role=payload.role,
                actor_id=None,
            )
    except ApiError as error:
        print(error.detail, file=sys.stderr)  # noqa: T201
        return 1
    finally:
        engine.dispose()
    print(f"Usuário criado: {user.email} ({user.role.value})")  # noqa: T201
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create-user", help="Cria um usuário.")
    create.add_argument("--email", required=True)
    create.add_argument("--role", choices=[r.value for r in UserRole], default=UserRole.USER.value)
    create.add_argument(
        "--password-stdin", action="store_true", help="Lê a senha da entrada padrão."
    )
    create.set_defaults(handler=create_user)
    args = parser.parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    sys.exit(main())
