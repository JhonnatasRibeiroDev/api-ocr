"""Geometria de retângulos para a classificação de páginas. Pura."""

from collections.abc import Sequence
from itertools import pairwise

from app.domain.results import BBox

# Acima disto o cálculo exato fica caro e não muda a decisão: usa-se a soma, limitada à página.
MAX_EXACT_RECTS = 400


def clip(box: BBox, width: float, height: float) -> BBox:
    x0, y0, x1, y1 = box
    return (max(x0, 0.0), max(y0, 0.0), min(x1, width), min(y1, height))


def area(box: BBox) -> float:
    return max(box[2] - box[0], 0.0) * max(box[3] - box[1], 0.0)


def union_area(boxes: Sequence[BBox]) -> float:
    """Área da união de retângulos alinhados aos eixos (sem contar duas vezes a sobreposição).

    Compressão de coordenadas em x e união dos intervalos de y em cada faixa. Para mais de
    `MAX_EXACT_RECTS` retângulos devolve a soma das áreas, que é um limite superior.
    """
    rects = [b for b in boxes if area(b) > 0]
    if not rects:
        return 0.0
    if len(rects) > MAX_EXACT_RECTS:
        return sum(area(b) for b in rects)
    xs = sorted({x for b in rects for x in (b[0], b[2])})
    total = 0.0
    for left, right in pairwise(xs):
        spans = sorted((b[1], b[3]) for b in rects if b[0] < right and b[2] > left)
        covered, end = 0.0, float("-inf")
        for top, bottom in spans:
            if top > end:
                covered += bottom - top
                end = bottom
            elif bottom > end:
                covered += bottom - end
                end = bottom
        total += covered * (right - left)
    return total


def merge_touching(boxes: Sequence[BBox], gap: float = 2.0) -> list[BBox]:
    """Funde retângulos que se sobrepõem ou ficam a menos de `gap` um do outro.

    Um scanner às vezes entrega a página em faixas; para o OCR interessa uma região só.
    """
    merged = [list(b) for b in boxes if area(b) > 0]
    changed = True
    while changed:
        changed = False
        for i in range(len(merged)):
            for j in range(i + 1, len(merged)):
                a, b = merged[i], merged[j]
                if (
                    a[0] - gap <= b[2]
                    and b[0] - gap <= a[2]
                    and a[1] - gap <= b[3]
                    and b[1] - gap <= a[3]
                ):
                    merged[i] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
                    del merged[j]
                    changed = True
                    break
            if changed:
                break
    ordered = sorted(merged, key=lambda r: (r[1], r[0]))
    return [(r[0], r[1], r[2], r[3]) for r in ordered]
