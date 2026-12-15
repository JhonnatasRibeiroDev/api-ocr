"""Exporta um snapshot determinístico do contrato da API."""

import json
from pathlib import Path

from app.main import create_app

path = Path(__file__).resolve().parents[1] / "docs" / "openapi.json"
path.write_text(
    json.dumps(create_app().openapi(), ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    encoding="utf-8",
)
