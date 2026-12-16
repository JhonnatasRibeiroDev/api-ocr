"""Exportação básica em Markdown: um título, uma seção por página e o texto escapado.

O texto vem de um arquivo de terceiros e deve ser tratado como hostil: quem renderiza o Markdown
em HTML não pode receber tags, links, imagens ou títulos que o PDF "escreveu". Por isso TODO
caractere com significado em Markdown é escapado. A estrutura de verdade (parágrafos, tabelas,
títulos) vem na Fase 5; aqui as linhas ficam como estão no documento, com quebra forçada.
"""

import re
from collections.abc import Iterable, Iterator

from app.domain.results import PageStatus, PageText

# Pontuação ASCII com significado no meio de uma linha. Escapar com "\" é sempre válido no
# CommonMark. `&` impede que "&lt;" vire "<" depois de renderizado.
_INLINE = re.compile(r"([\\`*_\[\]<>|~&])")
# Marcas que só valem no começo da linha: título (#), lista (- + *), citação (>), setext (= -),
# lista numerada (1. 1)) e cerca de código (~~~ ```).
_LINE_MARK = re.compile(r"^([#+\-=])")
_LINE_NUMBER = re.compile(r"^([0-9]{1,9})([.)])")

NEEDS_OCR_NOTE = (
    "> Esta página tem imagens que ainda precisam de OCR. "
    "O texto abaixo é só o que está digitalmente na página."
)
FAILED_NOTE = "> Não foi possível extrair o texto desta página."
_HARD_BREAK = "\\\n"


def escape_markdown(text: str) -> str:
    escaped = _INLINE.sub(r"\\\1", text)
    escaped = _LINE_MARK.sub(r"\\\1", escaped)
    return _LINE_NUMBER.sub(r"\1\\\2", escaped)


def export_markdown(title: str, pages: Iterable[PageText]) -> Iterator[str]:
    yield f"# {escape_markdown(' '.join(title.split()))}\n"
    for page in pages:
        yield f"\n## Página {page.page}\n\n"
        if page.status is PageStatus.NEEDS_OCR:
            yield f"{NEEDS_OCR_NOTE}\n\n"
        elif page.status is PageStatus.FAILED:
            yield f"{FAILED_NOTE}\n"
            continue
        if page.text:
            # `strip`: quatro espaços no começo virariam bloco de código.
            yield _HARD_BREAK.join(escape_markdown(line.strip()) for line in page.text.split("\n"))
            yield "\n"
