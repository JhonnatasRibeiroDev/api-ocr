"""O inspetor contra arquivos reais e hostis, e o isolamento de falhas do subprocesso."""

import contextlib
import json
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

import app.security.inspection as inspection
from app.core.errors import Unprocessable
from app.security.inspection import inspect_file
from tests.conftest import make_settings
from tests.factories import (
    REAL_PDF,
    make_encrypted_pdf,
    make_jpeg,
    make_pdf,
    make_png,
    make_png_bomb,
    make_tiff,
)


def _write(tmp_path: Path, content: bytes, name: str = "arquivo") -> Path:
    path = tmp_path / name
    path.write_bytes(content)
    return path


def _inspect(path: Path, kind: str, dpi: int = 300, **overrides: object):  # type: ignore[no-untyped-def]
    return inspect_file(path, kind, make_settings(**overrides), dpi)


class TestValidFiles:
    def test_real_mixed_document(self) -> None:
        """O PDF real do dataset: 3 páginas A4, ~8,7 megapixels cada a 300 DPI."""
        result = _inspect(REAL_PDF, "pdf")
        assert (result.kind, result.pages) == ("pdf", 3)
        assert 8_000_000 < result.max_page_pixels < 9_500_000

    def test_minimal_pdf_page_count(self, tmp_path: Path) -> None:
        assert _inspect(_write(tmp_path, make_pdf(pages=7)), "pdf").pages == 7

    def test_png_jpeg_and_multipage_tiff(self, tmp_path: Path) -> None:
        assert _inspect(_write(tmp_path, make_png(30, 20)), "png").pages == 1
        assert _inspect(_write(tmp_path, make_jpeg(30, 20)), "jpeg").pages == 1
        assert _inspect(_write(tmp_path, make_tiff(frames=3)), "tiff").pages == 3


class TestHostileFiles:
    @pytest.mark.parametrize(
        ("content", "kind", "code"),
        [
            (b"%PDF-1.4\nisto nao e um pdf\n", "pdf", "invalid_file"),
            (b"%PDF-1.4\n", "pdf", "invalid_file"),
            (make_pdf()[: len(make_pdf()) // 2], "pdf", None),  # truncado: pode ou não abrir
            (b"\x89PNG\r\n\x1a\ncorrompido", "png", "invalid_file"),
            (b"\xff\xd8\xffsem corpo de jpeg", "jpeg", "invalid_file"),
        ],
    )
    def test_corrupt_files_are_rejected_not_crashed(
        self, tmp_path: Path, content: bytes, kind: str, code: str | None
    ) -> None:
        path = _write(tmp_path, content)
        if code is None:
            # Rejeitar também é aceitável; o que não pode é derrubar o processo.
            with contextlib.suppress(Unprocessable):
                _inspect(path, kind)
            return
        with pytest.raises(Unprocessable) as exc:
            _inspect(path, kind)
        assert exc.value.code == code

    def test_encrypted_pdf(self, tmp_path: Path) -> None:
        with pytest.raises(Unprocessable) as exc:
            _inspect(_write(tmp_path, make_encrypted_pdf()), "pdf")
        assert exc.value.code == "encrypted_pdf"

    def test_too_many_pages(self, tmp_path: Path) -> None:
        path = _write(tmp_path, make_pdf(pages=30))
        with pytest.raises(Unprocessable) as exc:
            _inspect(path, "pdf", max_pdf_pages=10)
        assert exc.value.code == "too_many_pages"

    def test_huge_page_dimensions(self, tmp_path: Path) -> None:
        """Uma página de 14400 pt (200 polegadas) a 300 DPI exigiria ~3,6 gigapixels."""
        path = _write(tmp_path, make_pdf(width=14400, height=14400))
        with pytest.raises(Unprocessable) as exc:
            _inspect(path, "pdf")
        assert exc.value.code == "page_too_large"

    def test_the_requested_dpi_is_part_of_the_size_check(self, tmp_path: Path) -> None:
        """A mesma página A4 passa a 150 DPI e é recusada a 600 quando o teto de pixels é baixo."""
        path = _write(tmp_path, make_pdf(width=595, height=842))
        assert _inspect(path, "pdf", dpi=150, max_page_pixels=3_000_000).pages == 1
        with pytest.raises(Unprocessable) as exc:
            _inspect(path, "pdf", dpi=600, max_page_pixels=3_000_000)
        assert exc.value.code == "page_too_large"

    def test_decompression_bomb_png_is_refused_from_the_header_alone(self, tmp_path: Path) -> None:
        bomb = make_png_bomb(4000, 4000)  # 16 megapixels de zeros em poucos KB
        assert len(bomb) < 100_000
        path = _write(tmp_path, bomb)
        with pytest.raises(Unprocessable) as exc:
            _inspect(path, "png", max_page_pixels=1_000_000)
        assert exc.value.code == "page_too_large"

    def test_tiff_with_too_many_frames(self, tmp_path: Path) -> None:
        path = _write(tmp_path, make_tiff(frames=6))
        with pytest.raises(Unprocessable) as exc:
            _inspect(path, "tiff", max_pdf_pages=3)
        assert exc.value.code == "too_many_pages"

    def test_content_that_does_not_match_the_declared_kind(self, tmp_path: Path) -> None:
        with pytest.raises(Unprocessable) as exc:
            _inspect(_write(tmp_path, make_jpeg()), "png")
        assert exc.value.code == "invalid_file"


class TestSubprocessIsolation:
    """Se o parser nativo morrer ou travar, a API segue de pé e responde com erro controlado."""

    @staticmethod
    def _use_inspector(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, source: str) -> Path:
        script = tmp_path / "fake_inspector.py"
        script.write_text(textwrap.dedent(source))
        monkeypatch.setattr(inspection, "_INSPECTOR", script)
        return _write(tmp_path, make_pdf(), "alvo.pdf")

    def test_segfault_in_the_child_becomes_a_controlled_error(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        target = self._use_inspector(
            monkeypatch, tmp_path, "import os, signal\nos.kill(os.getpid(), signal.SIGSEGV)\n"
        )
        with pytest.raises(Unprocessable) as exc:
            _inspect(target, "pdf")
        assert exc.value.code == "inspection_failed"

    def test_a_hung_child_is_killed_by_the_timeout(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        target = self._use_inspector(monkeypatch, tmp_path, "import time\ntime.sleep(60)\n")
        with pytest.raises(Unprocessable) as exc:
            _inspect(target, "pdf", inspector_timeout_seconds=1)
        assert exc.value.code == "inspection_timeout"

    @pytest.mark.parametrize(
        "body",
        ["print('isto nao e json')", "print('[1, 2, 3]')", "import sys; sys.exit(3)", ""],
    )
    def test_garbage_output_is_never_trusted(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, body: str
    ) -> None:
        target = self._use_inspector(monkeypatch, tmp_path, body + "\n")
        with pytest.raises(Unprocessable) as exc:
            _inspect(target, "pdf")
        assert exc.value.code == "inspection_failed"

    def test_the_child_does_not_inherit_the_apis_secrets(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setenv("JWT_SECRET", "segredo-que-o-filho-nao-pode-ver")
        target = self._use_inspector(
            monkeypatch,
            tmp_path,
            """
            import json, os
            leaked = [k for k in os.environ if k in ("JWT_SECRET", "DATABASE_URL", "REDIS_URL")]
            print(json.dumps({"ok": not leaked, "code": "leaked:" + ",".join(leaked),
                              "kind": "pdf", "pages": 1, "max_page_pixels": 1}))
            """,
        )
        assert _inspect(target, "pdf").pages == 1  # ok=True só se nada vazou

    def test_the_real_inspector_applies_os_limits_to_memory_and_file_writes(
        self, tmp_path: Path
    ) -> None:
        """Carrega o inspetor DE VERDADE, aplica os limites dele e tenta violá-los."""
        inspector = Path(inspection.__file__).with_name("inspector.py")
        probe = tmp_path / "probe.py"
        probe.write_text(
            textwrap.dedent(
                f"""
                import importlib.util, json
                spec = importlib.util.spec_from_file_location("inspector", {str(inspector)!r})
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                module._apply_limits(256, 5)
                result = {{}}
                try:
                    bytearray(900 * 1024 * 1024)
                    result["memory"] = "allocated"
                except MemoryError:
                    result["memory"] = "blocked"
                try:
                    with open({str(tmp_path / "escrito")!r}, "wb") as handle:
                        handle.write(b"x")
                    result["write"] = "allowed"
                except OSError:
                    result["write"] = "blocked"
                print(json.dumps(result))
                """
            )
        )
        completed = subprocess.run(  # noqa: S603
            [sys.executable, "-I", str(probe)],
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
        assert json.loads(completed.stdout) == {"memory": "blocked", "write": "blocked"}
        assert not (tmp_path / "escrito").exists() or (tmp_path / "escrito").stat().st_size == 0
