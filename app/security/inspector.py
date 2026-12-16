"""Inspetor de arquivos, executado em SUBPROCESSO ISOLADO.

Parsear PDF e imagem enviados por terceiros é a parte mais perigosa da ingestão: bibliotecas
nativas podem travar, consumir memória sem limite ou até falhar de forma fatal. Por isso este
arquivo roda num processo descartável, com limites do sistema operacional, e o processo da API só
lê o resultado.

REGRAS DESTE ARQUIVO
- Autocontido: não importa nada de `app`. É executado por caminho, com `python -I`.
- Só lê o arquivo recebido e escreve um JSON de uma linha no stdout.

Uso: inspector.py <kind> <caminho> <max_paginas> <max_pixels> <dpi> <memoria_mb> <cpu_s>
"""

import json
import resource
import sys
import warnings


def _emit(payload: dict[str, object]) -> None:
    sys.stdout.write(json.dumps(payload) + "\n")
    sys.stdout.flush()


def _fail(code: str, message: str) -> None:
    _emit({"ok": False, "code": code, "message": message})


def _apply_limits(memory_mb: int, cpu_seconds: int) -> None:
    limits = {
        resource.RLIMIT_AS: memory_mb * 1024 * 1024,  # memória virtual
        resource.RLIMIT_CPU: cpu_seconds,
        resource.RLIMIT_FSIZE: 0,  # não pode gravar arquivos
        resource.RLIMIT_CORE: 0,
        resource.RLIMIT_NOFILE: 64,
    }
    for which, value in limits.items():
        resource.setrlimit(which, (value, value))


def _inspect_pdf(path: str, max_pages: int, max_pixels: int, dpi: int) -> None:
    import pypdfium2 as pdfium

    try:
        document = pdfium.PdfDocument(path)
    except pdfium.PdfiumError as exc:
        if "password" in str(exc).lower():
            return _fail("encrypted_pdf", "PDF protegido por senha não pode ser processado.")
        return _fail("invalid_file", "O arquivo não é um PDF válido.")

    pages = len(document)
    if pages == 0:
        return _fail("invalid_file", "O PDF não tem páginas.")
    if pages > max_pages:
        return _fail("too_many_pages", f"O PDF tem {pages} páginas; o limite é {max_pages}.")

    largest = 0
    for index in range(pages):
        width_pt, height_pt = document.get_page_size(index)
        if width_pt <= 0 or height_pt <= 0:
            return _fail("invalid_file", f"A página {index + 1} tem dimensões inválidas.")
        pixels = int((width_pt / 72 * dpi) * (height_pt / 72 * dpi))
        largest = max(largest, pixels)
        if pixels > max_pixels:
            return _fail(
                "page_too_large",
                f"A página {index + 1} teria {pixels} pixels a {dpi} DPI; o limite é {max_pixels}.",
            )
    _emit({"ok": True, "kind": "pdf", "pages": pages, "max_page_pixels": largest})


_PIL_FORMATS = {"png": "PNG", "jpeg": "JPEG", "tiff": "TIFF"}


def _inspect_image(kind: str, path: str, max_pages: int, max_pixels: int) -> None:
    from PIL import Image, UnidentifiedImageError

    Image.MAX_IMAGE_PIXELS = max_pixels
    warnings.simplefilter("error", Image.DecompressionBombWarning)
    try:
        with Image.open(path) as image:
            if image.format != _PIL_FORMATS[kind]:
                return _fail("invalid_file", "O conteúdo não corresponde ao formato declarado.")
            frames = int(getattr(image, "n_frames", 1))
            if frames > max_pages:
                return _fail(
                    "too_many_pages", f"A imagem tem {frames} quadros; o limite é {max_pages}."
                )
            largest = 0
            for frame in range(frames):
                image.seek(frame)
                width, height = image.size
                if width * height > max_pixels:
                    return _fail(
                        "page_too_large",
                        f"O quadro {frame + 1} tem {width * height} pixels; "
                        f"o limite é {max_pixels}.",
                    )
                largest = max(largest, width * height)
            image.seek(0)
            image.verify()  # confere a integridade da estrutura sem decodificar tudo
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        return _fail("page_too_large", "A imagem excede o limite de pixels.")
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
        return _fail("invalid_file", "O arquivo não é uma imagem válida.")
    _emit({"ok": True, "kind": kind, "pages": frames, "max_page_pixels": largest})


def main(argv: list[str]) -> int:
    kind, path = argv[1], argv[2]
    max_pages, max_pixels, dpi, memory_mb, cpu_seconds = (int(x) for x in argv[3:8])
    _apply_limits(memory_mb, cpu_seconds)
    try:
        if kind == "pdf":
            _inspect_pdf(path, max_pages, max_pixels, dpi)
        else:
            _inspect_image(kind, path, max_pages, max_pixels)
    except MemoryError:
        _fail("resource_limit", "O arquivo excede o limite de memória de inspeção.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
