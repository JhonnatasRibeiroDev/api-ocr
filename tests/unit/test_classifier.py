import pytest

from app.domain.results import PageClass, PageSignals, PageStatus
from app.pipeline.classification.classifier import classify

W, H = 595.0, 842.0


def signals(**over: float) -> PageSignals:
    base = {
        "native_chars": 0, "invalid_chars": 0, "invisible_chars": 0, "text_coverage": 0.0,
        "image_coverage": 0.0, "image_count": 0, "small_image_count": 0, "path_count": 0,
    }  # fmt: skip
    base.update(over)
    return PageSignals(**base)


COLUMNS = [(41.4, 107.9, 291.1, 749.5), (303.9, 110.2, 554.3, 751.8)]


def run(sig: PageSignals, boxes=None):  # type: ignore[no-untyped-def]
    return classify(width=W, height=H, signals=sig, image_boxes=boxes or [])


class TestMeasuredOnTheRealDocument:
    """Valores medidos no documento misto do projeto (pypdfium2, ver docstring do classificador)."""

    def test_page_1_is_digital(self) -> None:
        result = run(signals(native_chars=2769, text_coverage=0.38, image_coverage=0.0004))
        assert result.page_class is PageClass.DIGITAL
        assert result.status is PageStatus.EXTRACTED
        assert result.ocr_regions == []

    @pytest.mark.parametrize("chars", [132, 108])
    def test_pages_2_and_3_are_scanned_despite_having_a_native_header(self, chars: int) -> None:
        sig = signals(native_chars=chars, text_coverage=0.03, image_coverage=0.64, image_count=2)
        result = run(sig, COLUMNS)
        assert result.page_class is PageClass.SCANNED
        assert result.status is PageStatus.NEEDS_OCR
        assert result.ocr_regions == COLUMNS  # OCR só nas imagens, não na página inteira
        assert [w.code for w in result.warnings] == ["partial_native_text"]


class TestEachRule:
    def test_blank_page_is_empty(self) -> None:
        result = run(signals())
        assert (result.page_class, result.status) == (PageClass.EMPTY, PageStatus.EMPTY)
        assert result.ocr_regions == []

    def test_only_a_logo_is_still_empty_but_says_so(self) -> None:
        result = run(signals(small_image_count=1))
        assert result.page_class is PageClass.EMPTY
        assert [w.code for w in result.warnings] == ["small_images_ignored"]

    def test_many_vector_objects_and_no_text_is_unknown_not_empty(self) -> None:
        result = run(signals(path_count=120))
        assert result.page_class is PageClass.UNKNOWN
        assert result.status is PageStatus.NEEDS_OCR
        assert result.ocr_regions == [(0.0, 0.0, W, H)]  # sem saber onde, a página inteira
        assert [w.code for w in result.warnings] == ["vector_only_content"]

    def test_few_vector_objects_and_no_text_is_empty(self) -> None:
        assert run(signals(path_count=10)).page_class is PageClass.EMPTY

    def test_garbled_text_layer_is_unknown_even_with_lots_of_text(self) -> None:
        result = run(signals(native_chars=1000, invalid_chars=300, text_coverage=0.4))
        assert result.page_class is PageClass.UNKNOWN
        assert [w.code for w in result.warnings] == ["unreliable_text_layer"]

    def test_a_few_invalid_glyphs_do_not_condemn_the_page(self) -> None:
        result = run(signals(native_chars=1000, invalid_chars=20, text_coverage=0.4))
        assert result.page_class is PageClass.DIGITAL

    def test_invisible_text_over_a_full_page_image_is_a_searchable_pdf(self) -> None:
        sig = signals(
            native_chars=3000, invisible_chars=3000, text_coverage=0.5,
            image_coverage=0.98, image_count=1,
        )  # fmt: skip
        result = run(sig, [(0, 0, W, H)])
        assert result.page_class is PageClass.DIGITAL
        assert result.status is PageStatus.EXTRACTED
        assert [w.code for w in result.warnings] == ["third_party_ocr_layer"]

    def test_substantial_native_text_next_to_a_dominant_image_is_mixed(self) -> None:
        sig = signals(native_chars=1500, text_coverage=0.3, image_coverage=0.55, image_count=1)
        result = run(sig, [(50, 400, 550, 800)])
        assert result.page_class is PageClass.MIXED
        assert result.status is PageStatus.NEEDS_OCR
        assert result.ocr_regions == [(50, 400, 550, 800)]

    def test_a_moderate_image_with_real_text_is_mixed(self) -> None:
        sig = signals(native_chars=400, text_coverage=0.2, image_coverage=0.2, image_count=1)
        assert run(sig, [(0, 0, 300, 400)]).page_class is PageClass.MIXED

    def test_a_moderate_image_with_almost_no_text_is_scanned(self) -> None:
        sig = signals(native_chars=5, text_coverage=0.01, image_coverage=0.2, image_count=1)
        assert run(sig, [(0, 0, 300, 400)]).page_class is PageClass.SCANNED

    def test_a_small_image_and_nothing_else_is_raster_content(self) -> None:
        sig = signals(image_coverage=0.05, image_count=1)
        result = run(sig, [(10, 10, 200, 150)])
        assert result.page_class is PageClass.SCANNED
        assert result.ocr_regions == [(10, 10, 200, 150)]

    def test_a_short_text_page_with_no_images_is_digital(self) -> None:
        result = run(signals(native_chars=12, text_coverage=0.01))
        assert (result.page_class, result.status) == (PageClass.DIGITAL, PageStatus.EXTRACTED)

    def test_a_pure_image_page_covers_the_whole_page(self) -> None:
        sig = signals(image_coverage=1.0, image_count=1)
        result = run(sig, [(0, 0, W, H)])
        assert result.page_class is PageClass.SCANNED
        assert result.ocr_regions == [(0, 0, W, H)]

    def test_scanned_without_known_image_boxes_falls_back_to_the_whole_page(self) -> None:
        result = run(signals(image_coverage=0.9, image_count=1), [])
        assert result.ocr_regions == [(0.0, 0.0, W, H)]


@pytest.mark.parametrize("coverage", [0.0, 0.05, 0.09, 0.10, 0.3, 0.49, 0.5, 0.9, 1.0])
def test_every_page_gets_exactly_one_class_and_a_consistent_status(coverage: float) -> None:
    """Nenhuma combinação de medidas pode escapar da classificação ou ficar incoerente."""
    for chars in (0, 5, 50, 5000):
        sig = signals(
            native_chars=chars, text_coverage=min(chars / 5000, 0.5),
            image_coverage=coverage, image_count=1 if coverage else 0,
        )  # fmt: skip
        result = run(sig, [(0, 0, 100, 100)] if coverage else [])
        needs_ocr = result.page_class in (PageClass.SCANNED, PageClass.MIXED, PageClass.UNKNOWN)
        assert (result.status is PageStatus.NEEDS_OCR) == needs_ocr
        assert bool(result.ocr_regions) == needs_ocr
