"""Exportadores: TXT, Markdown (com texto hostil renderizado de verdade) e JSON em fluxo."""

import json
import uuid
from html.parser import HTMLParser

import pytest
from markdown_it import MarkdownIt

from app.domain.results import SCHEMA_VERSION, EngineRef, PageStatus, PageText
from app.pipeline.exporters.json_export import stream_result
from app.pipeline.exporters.markdown import (
    FAILED_NOTE,
    NEEDS_OCR_NOTE,
    escape_markdown,
    export_markdown,
)
from app.pipeline.exporters.txt import PAGE_SEPARATOR, export_txt
from app.pipeline.extraction.assemble import build_page_result
from app.schemas.results import DocumentResult, DocumentResultHeader, ResultSummary
from tests.pipeline_helpers import raw_line, raw_page


def text(page: int, body: str, status: PageStatus = PageStatus.EXTRACTED) -> PageText:
    return PageText(page=page, status=status, text=body)


class TestTxt:
    def test_pages_are_separated_by_form_feed_like_pdftotext(self) -> None:
        out = "".join(export_txt([text(1, "um\ndois"), text(2, "três")]))
        assert out == f"um\ndois\n{PAGE_SEPARATOR}três\n"
        assert out.split("\f") == ["um\ndois\n", "três\n"]

    def test_an_empty_page_keeps_its_place(self) -> None:
        out = "".join(export_txt([text(1, "a"), text(2, "", PageStatus.EMPTY), text(3, "c")]))
        assert out.split("\f") == ["a\n", "", "c\n"]

    def test_no_pages_is_an_empty_file(self) -> None:
        assert "".join(export_txt([])) == ""


class _VisibleText(HTMLParser):
    """O que um leitor veria: o texto das tags, com <br> como quebra de linha."""

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "br":
            self.parts.append("\n")


def render(markdown: str) -> str:
    # Preset "commonmark" deixa o HTML cru passar: se o escape falhar, a tag aparece na saída.
    return str(MarkdownIt("commonmark").render(markdown))


def visible_text(rendered: str) -> str:
    parser = _VisibleText()
    parser.feed(rendered)
    return "".join(parser.parts)


HOSTILE_LINES = [
    "<script>alert(1)</script>",
    "[clique aqui](javascript:alert(1))",
    "![pixel](http://evil.example/p.png)",
    "# Título falso",
    "## Outro título",
    "- item de lista",
    "* outro item",
    "+ mais um",
    "1. lista numerada",
    "2) outra numerada",
    "> citação falsa",
    "---",
    "===",
    "***",
    "```js",
    "~~~",
    "&lt;b&gt; &amp; &#60;",
    "<https://evil.example>",
    "| a | b |",
    "_ênfase_ e *negrito* e ~~riscado~~",
    "[ref]: http://evil.example",
    "C:\\pasta\\",
    "<img src=x onerror=alert(1)>",
    "<!-- comentário -->",
    "    quatro espaços (viraria código)",
]


FORBIDDEN_TAGS = (
    "<script", "<a ", "<img", "<ul", "<ol", "<li", "<blockquote", "<hr", "<pre", "<code",
    "<em>", "<strong>", "<table", "<s>", "<!--", "<h3", "<h4",
)  # fmt: skip


class TestMarkdown:
    def test_structure_has_a_title_and_one_section_per_page(self) -> None:
        out = "".join(export_markdown("relatório.pdf", [text(1, "a\nb"), text(2, "c")]))
        assert out == "# relatório.pdf\n\n## Página 1\n\na\\\nb\n\n## Página 2\n\nc\n"

    def test_pages_that_need_ocr_or_failed_say_so_instead_of_looking_complete(self) -> None:
        out = "".join(
            export_markdown(
                "d",
                [
                    text(1, "cabeçalho", PageStatus.NEEDS_OCR),
                    text(2, "", PageStatus.FAILED),
                ],
            )
        )
        assert NEEDS_OCR_NOTE in out
        assert FAILED_NOTE in out
        assert out.index(NEEDS_OCR_NOTE) < out.index("cabeçalho")

    def test_hostile_text_renders_as_plain_text_never_as_markup(self) -> None:
        body = "\n".join(HOSTILE_LINES)
        rendered = render("".join(export_markdown("documento.pdf", [text(1, body)])))

        # Só o título e o cabeçalho da página são markup; nada do PDF virou estrutura.
        for tag in FORBIDDEN_TAGS:
            assert tag not in rendered, f"{tag!r} apareceu: {rendered}"
        assert rendered.count("<h1>") == 1
        assert rendered.count("<h2>") == 1
        assert rendered.count("<p>") == 1  # um único parágrafo, com quebras forçadas

        # E o leitor vê exatamente o texto do documento, linha por linha.
        visible = visible_text(rendered)
        shown = [line.strip() for line in visible.split("\n") if line.strip()]
        assert shown[2:] == [line.strip() for line in HOSTILE_LINES]  # depois do título e da seção

    def test_a_hostile_title_is_escaped_too(self) -> None:
        rendered = render("".join(export_markdown("<script>x</script> [a](b)\n# c", [])))
        assert "<script" not in rendered
        assert "<a " not in rendered
        assert rendered.count("<h1>") == 1

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("1. item", "1\\. item"),
            ("# t", "\\# t"),
            ("a_b", "a\\_b"),
            ("[x](y)", "\\[x\\](y)"),
            ("C:\\d\\", "C:\\\\d\\\\"),
            ("texto normal, com pontuação.", "texto normal, com pontuação."),
        ],
    )
    def test_escape_examples(self, raw: str, expected: str) -> None:
        assert escape_markdown(raw) == expected


def make_header(pages: int) -> DocumentResultHeader:
    return DocumentResultHeader(
        schema_version=SCHEMA_VERSION,
        document_id=uuid.uuid4(),
        job_id=uuid.uuid4(),
        filename="x.pdf",
        kind="pdf",
        page_count=pages,
        engines=[EngineRef(name="pypdfium2", version="1")],
        summary=ResultSummary(
            pages_selected=pages,
            pages_by_status={"extracted": pages},
            pages_needing_ocr=[],
            pages_failed=[],
            complete=True,
        ),
    )


def make_pages(count: int):  # type: ignore[no-untyped-def]
    engine = EngineRef(name="pypdfium2", version="1")
    return [
        build_page_result(
            raw_page([raw_line(f"linha da página {n}", (10, 10, 200, 22))], page=n), engine
        )
        for n in range(1, count + 1)
    ]


class TestJson:
    def test_the_stream_is_one_valid_document_of_the_canonical_model(self) -> None:
        body = b"".join(stream_result(make_header(3), make_pages(3)))
        document = DocumentResult.model_validate_json(body)
        assert [p.page for p in document.pages] == [1, 2, 3]
        assert document.schema_version == SCHEMA_VERSION
        assert document.pages[1].blocks[0].text == "linha da página 2"

    def test_no_pages_is_still_valid_json(self) -> None:
        body = b"".join(stream_result(make_header(0), []))
        assert json.loads(body)["pages"] == []

    def test_words_can_be_left_out_and_nothing_else_changes(self) -> None:
        pages = make_pages(2)
        with_words = json.loads(b"".join(stream_result(make_header(2), pages)))
        without = json.loads(b"".join(stream_result(make_header(2), pages, include_words=False)))
        for block in (b for page in with_words["pages"] for b in page["blocks"]):
            assert block["words"]
        for page in without["pages"]:
            assert all("words" not in block for block in page["blocks"])
            for block in page["blocks"]:
                block_with_words = next(
                    b for p in with_words["pages"] for b in p["blocks"] if b["id"] == block["id"]
                )
                assert {k: v for k, v in block_with_words.items() if k != "words"} == block

    def test_it_is_produced_page_by_page_not_all_at_once(self) -> None:
        chunks = list(stream_result(make_header(3), make_pages(3)))
        assert len(chunks) >= 3 + 2  # cabeçalho + 3 páginas + separadores + fechamento
        assert chunks[0].endswith(b'"pages":[')
        assert chunks[-1] == b"]}"
