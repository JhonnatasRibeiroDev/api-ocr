"""Executa a extração de verdade (subprocesso + PDFium) e devolve resultados canônicos."""

import time
from pathlib import Path

from app.domain.results import PageResult
from app.pipeline.extraction.assemble import build_page_result, failed_page
from app.pipeline.extraction.runner import Opened, PageFailure, RawPage, extract
from tests.conftest import make_settings


def extract_results(
    path: Path, pages: list[int] | None = None, *, kind: str = "pdf", **settings: object
) -> list[PageResult]:
    """Uma `PageResult` por página pedida (`failed` quando a página falhou)."""
    cfg = make_settings(**settings)
    if pages is None:
        pages = [1]
    results: list[PageResult] = []
    engine = None
    for event in extract(path, kind, pages, cfg, deadline=time.monotonic() + 120):
        if isinstance(event, Opened):
            engine = event.engine
        elif isinstance(event, RawPage):
            assert engine is not None
            results.append(build_page_result(event.data, engine))
        elif isinstance(event, PageFailure):
            results.append(failed_page(event, engine))
    return results


def extract_bytes(
    data: bytes,
    tmp_path: Path,
    pages: list[int] | None = None,
    *,
    name: str = "arquivo.pdf",
    kind: str = "pdf",
    **settings: object,
) -> list[PageResult]:
    path = tmp_path / name
    path.write_bytes(data)
    return extract_results(path, pages, kind=kind, **settings)


def raw_line(text: str, bbox: tuple[float, float, float, float], *words: str) -> dict[str, object]:
    """Uma linha como o extrator a entrega. Sem `words`, uma palavra por pedaço do texto."""
    pieces = list(words) or text.split()
    x0, y0, x1, y1 = bbox
    step = (x1 - x0) / max(len(pieces), 1)
    return {
        "text": text,
        "bbox": list(bbox),
        "words": [
            {"text": w, "bbox": [x0 + i * step, y0, x0 + (i + 1) * step, y1]}
            for i, w in enumerate(pieces)
        ],
    }


def raw_page(
    lines: list[dict[str, object]] | None = None,
    *,
    page: int = 1,
    width: float = 600.0,
    height: float = 800.0,
    images: list[list[float]] | None = None,
    image_total: int | None = None,
    chars: int | None = None,
    paths: int = 0,
    invisible: int = 0,
    truncated: bool = False,
    rotation: int = 0,
    unit: str = "pt",
) -> dict[str, object]:
    """Evento `page` do extrator, para testar a montagem sem subprocesso."""
    lines = lines or []
    images = images or []
    if chars is None:
        chars = sum(len("".join(str(line["text"]).split())) for line in lines)
    return {
        "event": "page",
        "page": page,
        "width": width,
        "height": height,
        "rotation": rotation,
        "unit": unit,
        "chars": chars,
        "truncated": truncated,
        "lines": lines,
        "images": images,
        "image_total": len(images) if image_total is None else image_total,
        "paths": paths,
        "invisible_chars": invisible,
    }
