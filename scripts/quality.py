"""Executa localmente os verificadores usados no CI."""

import subprocess
import sys

COMMANDS = [
    ["ruff", "check", "app", "alembic", "tests", "scripts"],
    ["ruff", "format", "--check", "app", "alembic", "tests", "scripts"],
    ["mypy", "app"],
    ["lint-imports", "--no-cache"],
    ["pytest", "--cov=app", "--cov-report=term-missing", "--cov-fail-under=80"],
]

for command in COMMANDS:
    print("+", " ".join(command), flush=True)
    result = subprocess.run(command, check=False)
    if result.returncode:
        sys.exit(result.returncode)
