import pytest

from app.core.errors import Unprocessable, UnsupportedMediaType
from app.security.uploads import (
    detect_kind,
    parse_page_spec,
    sanitize_filename,
    validate_declared_type,
)
from tests.factories import make_jpeg, make_pdf, make_png, make_tiff


class TestDetectKind:
    @pytest.mark.parametrize(
        ("content", "kind"),
        [
            (make_pdf(), "pdf"),
            (make_png(), "png"),
            (make_jpeg(), "jpeg"),
            (make_tiff(), "tiff"),
        ],
    )
    def test_recognizes_supported_types_by_signature(self, content: bytes, kind: str) -> None:
        assert detect_kind(content[:16]) == kind

    @pytest.mark.parametrize(
        "content",
        [
            b"",
            b"texto qualquer",
            b"<html><script>alert(1)</script>",
            b"PK\x03\x04zipfile",
            b"MZ\x90\x00executavel",
            b"\x7fELFbinario",
            b"GIF89a",
            b" %PDF-1.4",  # a assinatura precisa estar no início, sem lixo antes
            b"II+\x00bigtiff",
        ],
    )
    def test_rejects_everything_else(self, content: bytes) -> None:
        assert detect_kind(content) is None


class TestSanitizeFilename:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("relatório final.pdf", "relatório final.pdf"),
            ("../../etc/passwd", "passwd"),
            ("..\\..\\windows\\system32\\cmd.exe", "cmd.exe"),
            ("/abs/path/file.pdf", "file.pdf"),
            ("a/b/c.png", "c.png"),
            ("..", "documento"),
            ("", "documento"),
            (None, "documento"),
            ("   ", "documento"),
            ('evil"<>|?*.pdf', "evil______.pdf"),
            ("nome\x00com\x1fcontrole.pdf", "nomecomcontrole.pdf"),
            (".htaccess", "htaccess"),
        ],
    )
    def test_removes_paths_controls_and_dangerous_characters(
        self, raw: str | None, expected: str
    ) -> None:
        assert sanitize_filename(raw) == expected

    def test_never_exceeds_255_bytes_even_with_multibyte_characters(self) -> None:
        result = sanitize_filename("ç" * 400 + ".pdf")
        assert len(result.encode()) <= 255

    def test_result_never_contains_a_path_separator(self) -> None:
        for raw in ["a/b", "a\\b", "../x", "..\\x", "/x", "x/"]:
            assert "/" not in sanitize_filename(raw)
            assert "\\" not in sanitize_filename(raw)


class TestDeclaredType:
    def test_accepts_matching_declaration(self) -> None:
        validate_declared_type("pdf", "application/pdf", "doc.pdf")
        validate_declared_type("jpeg", "image/jpeg", "foto.JPG")
        validate_declared_type("tiff", "image/tiff", "scan.tif")

    @pytest.mark.parametrize("generic", [None, "", "application/octet-stream"])
    def test_accepts_generic_mime_when_extension_agrees(self, generic: str | None) -> None:
        validate_declared_type("pdf", generic, "doc.pdf")

    def test_accepts_missing_extension(self) -> None:
        validate_declared_type("png", "image/png", "semextensao")

    def test_accepts_mime_with_parameters(self) -> None:
        validate_declared_type("pdf", "application/pdf; charset=binary", "a.pdf")

    def test_rejects_content_declared_as_another_type(self) -> None:
        with pytest.raises(UnsupportedMediaType) as exc:
            validate_declared_type("png", "application/pdf", "a.pdf")
        assert exc.value.code == "content_type_mismatch"
        assert exc.value.status_code == 415

    def test_rejects_extension_that_contradicts_the_content(self) -> None:
        with pytest.raises(UnsupportedMediaType) as exc:
            validate_declared_type("png", "application/octet-stream", "fatura.pdf")
        assert exc.value.code == "extension_mismatch"


class TestPageSpec:
    @pytest.mark.parametrize(
        ("spec", "total", "expected"),
        [
            ("1", 5, [1]),
            ("1-3", 5, [1, 2, 3]),
            ("1-3,5", 5, [1, 2, 3, 5]),
            ("5,1,3", 5, [1, 3, 5]),
            ("2-4,3-5", 5, [2, 3, 4, 5]),
        ],
    )
    def test_valid_specs(self, spec: str, total: int, expected: list[int]) -> None:
        assert parse_page_spec(spec, total) == expected

    @pytest.mark.parametrize(
        "spec",
        ["", "0", "3-1", "a", "1-", "-3", "1,,2", "1;2", "1 2", "1-2-3", "01x", "9" * 7, "../1"],
    )
    def test_invalid_syntax_or_range(self, spec: str) -> None:
        with pytest.raises(Unprocessable) as exc:
            parse_page_spec(spec, 100)
        assert exc.value.code == "invalid_pages"

    def test_rejects_page_beyond_document(self) -> None:
        with pytest.raises(Unprocessable) as exc:
            parse_page_spec("1-9", 3)
        assert "3" in exc.value.detail

    def test_rejects_absurdly_long_selection(self) -> None:
        with pytest.raises(Unprocessable):
            parse_page_spec(",".join(["1"] * 101), 10)
