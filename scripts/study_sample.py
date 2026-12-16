"""Build a deterministic G1 sample manifest and local PDF analysis report."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from app.modules.extract.study import render_report, run_study


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Select a seeded, metadata-stratified G1 sample from a local JSON catalog "
            "and analyze only its already-local PDFs."
        )
    )
    parser.add_argument("--catalog", required=True, type=Path, help="Catálogo JSON local")
    parser.add_argument("--manifest", required=True, type=Path, help="Saída JSON do manifesto")
    parser.add_argument("--report", type=Path, help="Saída Markdown do resumo")
    parser.add_argument(
        "--as-of", required=True, type=date.fromisoformat, help="Data de referência YYYY-MM-DD"
    )
    parser.add_argument("--seed", type=int, default=20261215, help="Semente aleatória fixa")
    args = parser.parse_args(argv)

    try:
        manifest = run_study(args.catalog.resolve(), as_of=args.as_of, seed=args.seed)
        args.manifest.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        if args.report:
            args.report.write_text(render_report(manifest), encoding="utf-8")
    except (OSError, ValueError) as exc:
        print(f"Erro no estudo local: {exc}", file=sys.stderr)
        return 2

    print(
        f"Manifesto: {args.manifest} ({manifest['selected_count']}/"
        f"{manifest['sample_target']} selecionadas); semente={manifest['seed']}"
    )
    if args.report:
        print(f"Relatório: {args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
