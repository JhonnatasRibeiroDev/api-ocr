"""Montagem do resultado canônico a partir do que o extrator mediu (sem subprocesso)."""

import json

from app.domain.results import (
    BlockSource,
    EngineRef,
    PageClass,
    PageStatus,
)
from app.pipeline.extraction.assemble import build_page_result, failed_page
from app.pipeline.extraction.runner import PageFailure
from tests.pipeline_helpers import raw_line, raw_page

ENGINE = EngineRef(name="pypdfium2", version="5.15.2")


def build(**kwargs: object):  # type: ignore[no-untyped-def]
    lines = kwargs.pop("lines", [])
    return build_page_result(raw_page(lines, **kwargs), ENGINE)  # type: ignore[arg-type]


class TestBlocks:
    def test_blocks_are_native_lines_in_stream_order_with_stable_ids(self) -> None:
        page = build(
            lines=[
                raw_line("Primeira linha de texto", (50, 100, 300, 112)),
                raw_line("Segunda linha de texto", (50, 120, 300, 132)),
            ],
            page=3,
        )
        assert [(b.id, b.order, b.text) for b in page.blocks] == [
            ("p3-l0", 0, "Primeira linha de texto"),
            ("p3-l1", 1, "Segunda linha de texto"),
        ]
        assert all(b.source is BlockSource.NATIVE and b.engine == "pypdfium2" for b in page.blocks)
        assert all(b.confidence is None for b in page.blocks)  # confiança nativa não existe
        assert page.text == "Primeira linha de texto\nSegunda linha de texto"
        assert page.engines == [ENGINE]

    def test_raw_text_is_kept_only_when_normalization_changed_the_text(self) -> None:
        page = build(
            lines=[
                raw_line("oﬃcial", (0, 0, 50, 10)),  # ligadura: muda
                raw_line("já normal", (0, 20, 50, 30)),
                raw_line("  espaços   sobrando ", (0, 40, 90, 50)),
            ]
        )
        assert [(b.text, b.raw_text) for b in page.blocks] == [
            ("official", "oﬃcial"),
            ("já normal", None),
            ("espaços sobrando", "  espaços   sobrando "),
        ]

    def test_a_line_with_only_technical_noise_is_dropped_and_ids_stay_dense(self) -> None:
        page = build(
            lines=[
                raw_line("antes", (0, 0, 30, 10)),
                raw_line("\u200b \u00a0 \x07", (0, 20, 30, 30), "\u200b"),
                raw_line("depois", (0, 40, 30, 50)),
            ]
        )
        assert [(b.id, b.order) for b in page.blocks] == [("p1-l0", 0), ("p1-l1", 1)]
        assert page.text == "antes\ndepois"

    def test_invalid_glyphs_are_kept_and_counted_never_erased(self) -> None:
        page = build(lines=[raw_line("ab�cd", (0, 0, 60, 10))])
        assert page.blocks[0].text == "ab�cd"
        assert page.signals.invalid_chars == 2

    def test_nul_and_lone_surrogates_never_reach_the_stored_json(self) -> None:
        """O Postgres recusa NUL em texto e em JSONB; o resultado tem de ser armazenável."""
        page = build(lines=[raw_line("a\x00b\ud800c", (0, 0, 60, 10), "a\x00b\ud800c")])
        assert page.blocks[0].text == "abc"
        dumped = json.dumps(page.model_dump(mode="json"), ensure_ascii=True)
        assert "\\u0000" not in dumped
        assert "\\ud800" not in dumped

    def test_words_are_normalized_and_empty_ones_dropped(self) -> None:
        line = raw_line("a b", (0, 0, 30, 10), "ﬁm", "\u200b", "ok")
        (block,) = build(lines=[line]).blocks
        assert block.words is not None
        assert [w.text for w in block.words] == ["fim", "ok"]

    def test_line_without_any_word_has_no_words_field(self) -> None:
        line = raw_line("texto", (0, 0, 30, 10))
        line["words"] = []
        (block,) = build(lines=[line]).blocks
        assert block.words is None


class TestSignalsAndClassification:
    def test_text_coverage_is_the_union_area_of_the_lines(self) -> None:
        # Duas linhas sobrepostas de 300x100 e 300x100 deslocadas em 50: união = 300 x 150.
        page = build(
            lines=[
                raw_line("a" * 20, (0, 0, 300, 100)),
                raw_line("b" * 20, (0, 50, 300, 150)),
            ],
            width=600,
            height=800,
        )
        assert page.signals.text_coverage == 300 * 150 / (600 * 800)

    def test_only_images_of_at_least_one_percent_count_as_content(self) -> None:
        big = [0, 0, 300, 400]  # 25% da página
        logo = [500, 10, 540, 40]  # 0,25%
        page = build(images=[big, logo], width=600, height=800)
        assert page.signals.image_count == 1
        assert page.signals.small_image_count == 1
        assert page.signals.image_coverage == 0.25

    def test_images_beyond_the_extractor_cap_still_count_as_small(self) -> None:
        page = build(images=[[0, 0, 5, 5]], image_total=2000, width=600, height=800)
        assert page.signals.small_image_count == 2000

    def test_an_image_hanging_off_the_page_is_clipped_before_measuring(self) -> None:
        page = build(images=[[-300, -400, 300, 400]], width=600, height=800)  # só 1/4 dentro
        assert page.signals.image_coverage == 300 * 400 / (600 * 800)
        assert page.ocr_regions == [(0.0, 0.0, 300.0, 400.0)]

    def test_an_image_entirely_off_the_page_is_not_content(self) -> None:
        page = build(images=[[700, 900, 900, 1100]], width=600, height=800)
        assert page.signals.image_count == 0
        assert page.classification is PageClass.EMPTY

    def test_digital_page_has_no_ocr_regions(self) -> None:
        page = build(lines=[raw_line("texto digital suficiente aqui", (50, 50, 400, 62))])
        assert (page.classification, page.status) == (PageClass.DIGITAL, PageStatus.EXTRACTED)
        assert page.ocr_regions == []

    def test_touching_scan_strips_become_one_ocr_region(self) -> None:
        page = build(images=[[0, 0, 600, 400], [0, 400, 600, 800]])
        assert page.ocr_regions == [(0.0, 0.0, 600.0, 800.0)]

    def test_truncation_is_reported_as_a_warning(self) -> None:
        page = build(lines=[raw_line("texto " * 10, (0, 0, 300, 10))], truncated=True)
        assert "text_truncated" in {w.code for w in page.warnings}

    def test_image_page_keeps_pixel_units(self) -> None:
        page = build(width=200, height=100, images=[[0, 0, 200, 100]], unit="px")
        assert page.unit == "px"
        assert page.ocr_regions == [(0.0, 0.0, 200.0, 100.0)]


class TestFailedPage:
    def test_failed_page_carries_the_error_and_no_invented_measurements(self) -> None:
        failure = PageFailure(7, "extraction_timeout", "A extração desta página excedeu o tempo.")
        page = failed_page(failure, ENGINE)
        assert (page.page, page.status, page.classification) == (
            7,
            PageStatus.FAILED,
            PageClass.UNKNOWN,
        )
        assert page.error is not None
        assert (page.error.code, page.error.message) == (failure.code, failure.message)
        assert (page.width, page.height, page.text, page.blocks) == (0.0, 0.0, "", [])
        assert page.signals.native_chars == 0

    def test_failed_page_without_a_known_engine(self) -> None:
        page = failed_page(PageFailure(1, "page_failed", "x"), None)
        assert page.engines == []
