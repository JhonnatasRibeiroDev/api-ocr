"""Gera ou confere o contrato OpenAPI congelado em docs/openapi.json.

    python scripts/export_openapi.py           # reescreve docs/openapi.json
    python scripts/export_openapi.py --check   # sai com 1 se a API mudou sem o contrato

O contrato é a fonte de verdade para o frontend (repositório separado): mudar a API sem atualizar
este arquivo é uma quebra de contrato silenciosa.
"""

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# Importar a aplicação instancia o Celery global, que lê o ambiente. Valores fictícios, só se o
# ambiente não os definir: o schema OpenAPI não depende deles.
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://x:x@localhost/x")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
os.environ.setdefault("JWT_SECRET", "x" * 32)

from app.core.config import ApiSettings  # noqa: E402
from app.main import create_app  # noqa: E402

CONTRACT = ROOT / "docs" / "openapi.json"


def build_schema() -> dict[str, object]:
    """Schema gerado com valores fixos: não depende de .env nem do ambiente de quem roda."""
    settings = ApiSettings(
        _env_file=None,  # type: ignore[call-arg]
        database_url="postgresql+psycopg://x:x@localhost/x",  # type: ignore[arg-type]
        redis_url="redis://localhost:6379/0",  # type: ignore[arg-type]
        jwt_secret="x" * 32,  # type: ignore[arg-type]
        environment="test",
        docs_enabled=True,
    )
    return create_app(settings).openapi()


def render(schema: dict[str, object]) -> str:
    return json.dumps(schema, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--check", action="store_true", help="Só confere; não escreve.")
    args = parser.parse_args()

    expected = render(build_schema())
    if args.check:
        current = CONTRACT.read_text() if CONTRACT.exists() else ""
        if current != expected:
            print(  # noqa: T201
                "docs/openapi.json está desatualizado. Rode: python scripts/export_openapi.py",
                file=sys.stderr,
            )
            return 1
        return 0
    CONTRACT.parent.mkdir(parents=True, exist_ok=True)
    CONTRACT.write_text(expected)
    print(f"Contrato escrito em {CONTRACT.relative_to(ROOT)}")  # noqa: T201
    return 0


if __name__ == "__main__":
    sys.exit(main())
