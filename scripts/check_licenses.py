"""Bloqueia licenças AGPL no conjunto instalado verificado pelo CI."""

import json
import subprocess
import sys

result = subprocess.run(
    [sys.executable, "-m", "piplicenses", "--from=mixed", "--format=json"],
    check=True,
    capture_output=True,
    text=True,
)
packages = json.loads(result.stdout)
forbidden = [
    package
    for package in packages
    if "agpl" in package["License"].lower() or "affero" in package["License"].lower()
]
for package in forbidden:
    print(f"Licença bloqueada: {package['Name']} ({package['License']})", file=sys.stderr)
if forbidden:
    sys.exit(1)
print(f"Licenças verificadas: {len(packages)} pacotes, sem AGPL.")
