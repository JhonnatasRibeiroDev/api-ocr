"""Extrator falso, com páginas COMPLETAS e válidas, para exercitar o orquestrador.

Fala o mesmo protocolo do extrator real (NDJSON), mas o comportamento de cada página é combinado
no teste: normal, lenta, travada ou com queda fatal do processo. Serve para provar o que o PDFium
não consegue provocar sob demanda (queda no meio, lentidão, cancelamento a meio caminho).
"""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

_TEMPLATE = """
import json, os, signal, sys, time
PLAN = {plan!r}
TRACE = {trace!r}
SLOW_SECONDS = {slow!r}
pages = [int(p) for p in sys.argv[6].split(",")]
with open(TRACE, "a") as fh:
    fh.write(json.dumps({{"pid": os.getpid(), "pages": pages}}) + "\\n")

def emit(obj):
    sys.stdout.write(json.dumps(obj) + "\\n")
    sys.stdout.flush()

if PLAN.get("fatal"):
    emit({{"event": "fatal", "code": PLAN["fatal"]}})
    sys.exit(3)
ENGINE = {{"name": "fake", "version": "1"}}
emit({{"event": "opened", "kind": "pdf", "pages": {total}, "engine": ENGINE}})
for n in pages:
    action = PLAN.get(str(n), "ok")
    if action == "crash":
        os.kill(os.getpid(), signal.SIGSEGV)
    if action == "hang":
        time.sleep(600)
    if action == "slow":
        time.sleep(SLOW_SECONDS)
    text = "pagina %d do extrator falso" % n
    emit({{
        "event": "page", "page": n, "width": 600.0, "height": 800.0, "rotation": 0, "unit": "pt",
        "chars": len(text.replace(" ", "")), "truncated": False,
        "lines": [{{"text": text, "bbox": [10, 10, 300, 22],
                    "words": [{{"text": w, "bbox": [10, 10, 40, 22]}} for w in text.split()]}}],
        "images": [], "image_total": 0, "paths": 0, "invisible_chars": 0,
    }})
emit({{"event": "done"}})
"""


@dataclass
class FakeExtractor:
    directory: Path
    plan: dict[str, str] = field(default_factory=dict)  # "2": "crash" | "hang" | "slow"
    total_pages: int = 9
    slow_seconds: float = 1.0
    fatal: str | None = None

    def __post_init__(self) -> None:
        self.script = self.directory / "fake_extractor.py"
        self.trace = self.directory / "fake_trace.jsonl"
        plan: dict[str, object] = dict(self.plan)
        if self.fatal:
            plan["fatal"] = self.fatal
        self.script.write_text(
            _TEMPLATE.format(
                plan=plan, trace=str(self.trace), slow=self.slow_seconds, total=self.total_pages
            )
        )

    def runs(self) -> list[dict[str, object]]:
        if not self.trace.exists():
            return []
        return [json.loads(line) for line in self.trace.read_text().splitlines()]

    def alive_pids(self) -> list[int]:
        """Processos filhos que ainda existem (deve ser vazio quando o job terminou)."""
        alive = []
        for run in self.runs():
            pid = int(run["pid"])  # type: ignore[call-overload]
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                continue
            alive.append(pid)
        return alive
