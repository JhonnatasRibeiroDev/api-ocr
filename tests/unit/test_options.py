import pytest
from pydantic import ValidationError

from app.core.errors import Unprocessable
from app.schemas.documents import ProcessingOptions, ProcessingOptionsForm


@pytest.mark.parametrize("language", ["por", "por+eng", "por+eng+spa+fra+deu"])
def test_valid_languages(language: str) -> None:
    assert ProcessingOptions(language=language).language == language


@pytest.mark.parametrize(
    "language",
    [
        "por;rm -rf /",  # sufixo hostil: o regex do Pydantic não é fullmatch sem âncoras
        "por\n",
        "por\nrm",
        "por+eng+",
        "por+",
        "+por",
        "por eng",
        "POR",
        "pt",
        "portugues",
        "por+eng+spa+fra+deu+ita",  # mais de 5 idiomas
        "",
        "../etc",
        "por$(id)",
        "por`id`",
    ],
)
def test_hostile_or_malformed_languages_are_rejected(language: str) -> None:
    with pytest.raises(ValidationError):
        ProcessingOptions(language=language)


def test_json_options_reject_unknown_fields_but_form_options_ignore_them() -> None:
    """O formulário recebe o arquivo junto; os campos desconhecidos são barrados em outro ponto."""
    with pytest.raises(ValidationError):
        ProcessingOptions(**{"lenguage": "por"})
    assert ProcessingOptionsForm(**{"file": "x"}).language == "por"


@pytest.mark.parametrize(
    ("pages", "stored"),
    [("1-3,5", "1-3,5"), (" 2 ", "2"), ("1\n", "1"), (None, None), ("", None), ("   ", None)],
)
def test_valid_page_selections_are_normalised(pages: str | None, stored: str | None) -> None:
    assert ProcessingOptions(pages=pages).pages == stored


@pytest.mark.parametrize(
    "pages",
    ["abc", "0", "3-1", "1,,2", "1-", "-1", "1;2", "1" * 7, "1 2", "1\n2", "１"],  # noqa: RUF001
)
def test_invalid_page_selections_are_rejected_with_a_stable_error_code(pages: str) -> None:
    """Levanta ApiError (não ValidationError): o cliente recebe `code: invalid_pages`."""
    with pytest.raises(Unprocessable) as raised:
        ProcessingOptions(pages=pages)
    assert raised.value.code == "invalid_pages"
