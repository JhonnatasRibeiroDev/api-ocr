import random

import pytest

from app.pipeline.classification.geometry import (
    MAX_EXACT_RECTS,
    area,
    clip,
    merge_touching,
    union_area,
)


def test_union_of_disjoint_rectangles_is_the_sum() -> None:
    assert union_area([(0, 0, 10, 10), (20, 0, 30, 10)]) == 200


def test_overlap_is_not_counted_twice() -> None:
    # dois quadrados 10x10 sobrepostos em 5x10
    assert union_area([(0, 0, 10, 10), (5, 0, 15, 10)]) == 150


def test_a_rectangle_inside_another_adds_nothing() -> None:
    assert union_area([(0, 0, 100, 100), (10, 10, 20, 20)]) == 10_000


def test_identical_rectangles_count_once() -> None:
    assert union_area([(0, 0, 5, 5)] * 10) == 25


def test_degenerate_and_empty_inputs() -> None:
    assert union_area([]) == 0
    assert union_area([(0, 0, 0, 10), (5, 5, 5, 5), (3, 3, 1, 1)]) == 0


def test_matches_a_brute_force_grid_on_random_rectangles() -> None:
    rng = random.Random(7)  # noqa: S311 - dados de teste reproduzíveis, não é criptografia
    boxes = []
    for _ in range(25):
        x, y = rng.randrange(0, 80), rng.randrange(0, 80)
        boxes.append((x, y, x + rng.randrange(1, 30), y + rng.randrange(1, 30)))
    cells = {(cx, cy) for x0, y0, x1, y1 in boxes for cx in range(x0, x1) for cy in range(y0, y1)}
    assert union_area(boxes) == pytest.approx(len(cells))


def test_beyond_the_exact_limit_it_returns_an_upper_bound() -> None:
    boxes = [(0, 0, 10, 10)] * (MAX_EXACT_RECTS + 1)
    assert union_area(boxes) == 100 * (MAX_EXACT_RECTS + 1)  # superestima, nunca subestima


def test_area_and_clip() -> None:
    assert area((0, 0, 4, 5)) == 20
    assert area((5, 5, 1, 1)) == 0
    assert clip((-10, -10, 700, 900), 600, 800) == (0, 0, 600, 800)


def test_touching_strips_merge_into_one_region() -> None:
    strips = [(0, 0, 100, 50), (0, 50, 100, 100), (0, 100, 100, 150)]
    assert merge_touching(strips) == [(0, 0, 100, 150)]


def test_separate_columns_stay_separate() -> None:
    columns = [(41, 108, 291, 750), (304, 110, 554, 752)]  # as colunas do documento real
    assert merge_touching(columns) == columns


def test_merge_is_transitive() -> None:
    chain = [(0, 0, 10, 10), (9, 0, 20, 10), (19, 0, 30, 10)]
    assert merge_touching(chain) == [(0, 0, 30, 10)]
