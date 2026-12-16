"""Normalização inicial do texto extraído.

Regra de ouro: não "corrigir" em silêncio. Só se remove ruído técnico que não faz parte do conteúdo
(ligaturas tipográficas, hífen suave, espaços exóticos, caracteres de controle). Caracteres
inválidos (U+FFFD, uso privado) PERMANECEM: apagá-los esconderia perda de dados. O chamador guarda
o texto bruto sempre que a normalização o altera (`TextBlock.raw_text`).

Não junta palavras hifenizadas entre linhas: sem estrutura não dá para distinguir "adminis-" +
"tração" de "ex-" + "presidente".
"""

import re
import unicodedata

# Glifos de ligadura que viram letras comuns, para a busca achar "oficial" em "oﬃcial".
_LIGATURES = str.maketrans(
    {
        "ﬀ": "ff",
        "ﬁ": "fi",
        "ﬂ": "fl",
        "ﬃ": "ffi",
        "ﬄ": "ffl",
        "ﬅ": "st",
        "ﬆ": "st",
    }
)

# Invisíveis que não carregam conteúdo: hífen suave, espaço de largura zero, word joiner, BOM.
_INVISIBLE = {"­", "​", "⁠", "﻿"}
_CATEGORIES_TO_DROP = {"Cc", "Cs"}  # controles (inclui NUL, que o Postgres não aceita) e surrogates
_MULTIPLE_SPACES = re.compile(r" {2,}")


def normalize_text(raw: str) -> str:
    """Devolve o texto de UMA linha normalizado."""
    text = unicodedata.normalize("NFC", raw).translate(_LIGATURES)
    kept: list[str] = []
    for char in text:
        if char in _INVISIBLE:
            continue
        category = unicodedata.category(char)
        if category in _CATEGORIES_TO_DROP:
            if char in "\t":  # tabulação dentro da linha é um espaço
                kept.append(" ")
            continue
        # NBSP, espaço fino, ideográfico etc. viram espaço comum.
        kept.append(" " if category == "Zs" else char)
    return _MULTIPLE_SPACES.sub(" ", "".join(kept)).strip()


def strip_unstorable(raw: str) -> str:
    """Tira só o que o banco não consegue guardar: NUL e surrogates isolados.

    É o mínimo para guardar o texto bruto (`raw_text`) tal como veio: o resto, inclusive os demais
    caracteres de controle, fica como está.
    """
    return "".join(char for char in raw if char != "\x00" and unicodedata.category(char) != "Cs")


def is_invalid_char(char: str) -> bool:
    """Glifo sem significado: substituição, uso privado (fonte sem mapeamento) ou controle."""
    if char in "\t\r\n":
        return False
    return char == "�" or unicodedata.category(char) in {"Co", "Cc", "Cs"}
