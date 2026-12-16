import pytest

from app.pipeline.normalization.text import is_invalid_char, normalize_text


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  Presidente:   Dep.  Fulano ", "Presidente: Dep. Fulano"),
        ("oﬃcial ﬁnal ﬂuxo", "official final fluxo"),  # ligaduras viram letras
        ("adminis\u00adtração", "administração"),  # hífen suave some
        ("a\u200bb\u2060c\ufeffd", "abcd"),  # invisíveis sem conteúdo
        ("a\u00a0b\u2009c\u3000d", "a b c d"),  # espaços exóticos viram espaço comum
        ("col1\tcol2", "col1 col2"),
        ("a\x00b\x07c", "abc"),  # NUL e controles (o Postgres recusa NUL)
        ("é", "é"),  # NFC: acento decomposto vira o caractere composto
        ("Nº 054", "Nº 054"),  # não deve mexer em conteúdo legítimo
        ("", ""),
        ("   ", ""),
    ],
)
def test_normalizes_technical_noise_only(raw: str, expected: str) -> None:
    assert normalize_text(raw) == expected


def test_lone_surrogates_are_dropped_so_the_text_can_be_stored() -> None:
    assert normalize_text("a\ud800b") == "ab"


@pytest.mark.parametrize("char", ["�", "", "", "\x01", "\x7f"])
def test_invalid_glyphs_are_kept_by_normalization_but_flagged(char: str) -> None:
    """Remover U+FFFD esconderia perda de dados. Controles somem; os demais permanecem."""
    assert is_invalid_char(char)
    if char in {"�", "", ""}:
        assert char in normalize_text(f"a{char}b")


@pytest.mark.parametrize("char", ["a", "ç", " ", "\t", "\n", "\r", "1", "º", "-"])
def test_ordinary_characters_are_valid(char: str) -> None:
    assert not is_invalid_char(char)


def test_normalization_is_idempotent() -> None:
    once = normalize_text("  oﬃcial\u00a0\u00a0 café ")
    assert normalize_text(once) == once


def test_strip_unstorable_removes_only_what_the_database_refuses() -> None:
    from app.pipeline.normalization.text import strip_unstorable

    assert strip_unstorable("a\x00b\ud800c") == "abc"
    # O resto do texto bruto fica como veio, inclusive controles e glifos inválidos.
    assert strip_unstorable("a\x07b\ufffd\ue000 c") == "a\x07b\ufffd\ue000 c"
