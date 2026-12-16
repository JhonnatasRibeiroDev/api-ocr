"""Exportação em JSON, escrita aos poucos: um documento grande nunca vive inteiro na memória."""

from collections.abc import Iterable, Iterator

from pydantic import BaseModel

from app.domain.results import PageResult

_WITHOUT_WORDS = {"blocks": {"__all__": {"words"}}}


def stream_result(
    header: BaseModel, pages: Iterable[PageResult], *, include_words: bool = True
) -> Iterator[bytes]:
    """`{...cabeçalho, "pages": [página, página, ...]}`, uma página por vez.

    O cabeçalho é serializado pelo Pydantic e termina em `}`: reaproveitá-lo e abrir o campo
    `pages` ali garante que o formato é exatamente o do modelo `DocumentResult`.
    """
    head = header.model_dump_json().encode()
    yield head[:-1] + b',"pages":['
    exclude = None if include_words else _WITHOUT_WORDS
    for index, page in enumerate(pages):
        if index:
            yield b","
        yield page.model_dump_json(exclude=exclude).encode()
    yield b"]}"
