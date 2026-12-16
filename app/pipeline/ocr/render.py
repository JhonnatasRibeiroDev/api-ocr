"""Executa a rasterização em processo isolado."""

import subprocess
import sys
from pathlib import Path

from app.domain.results import BBox, PageResult

_RENDERER = Path(__file__).with_name("render_page.py")


def render_region(
    path: Path,
    kind: str,
    page: PageResult,
    region: BBox,
    *,
    dpi: int,
    memory_mb: int,
    max_pixels: int,
    timeout: float,
) -> bytes:
    args = [
        sys.executable,
        "-I",
        "-B",
        str(_RENDERER),
        kind,
        str(path.resolve()),
        str(page.page),
        str(dpi),
        str(page.width),
        str(page.height),
        *(str(v) for v in region),
        str(memory_mb),
        str(max_pixels),
    ]
    result = subprocess.run(  # noqa: S603
        args,
        capture_output=True,
        check=True,
        timeout=timeout,
        cwd="/",
        env={"PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8"},
    )
    return result.stdout
