"""Exportação em texto puro: o texto de cada página, separado por quebra de página (\\f).

É o mesmo formato do `pdftotext`: cada página termina em `\\n` e a próxima começa depois de um
`\\f`. Ferramentas de texto (`less`, `split`, `awk`) já sabem tratar o `\\f` como fim de página.
"""

from collections.abc import Iterable, Iterator

from app.domain.results import PageText

PAGE_SEPARATOR = "\f"


def export_txt(pages: Iterable[PageText]) -> Iterator[str]:
    first = True
    for page in pages:
        if not first:
            yield PAGE_SEPARATOR
        first = False
        if page.text:
            yield page.text
            yield "\n"
