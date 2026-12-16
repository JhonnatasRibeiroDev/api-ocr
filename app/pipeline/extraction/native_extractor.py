"""Extrator de texto nativo e de medidas de página, executado em SUBPROCESSO ISOLADO.

O PDFium é código nativo que lê arquivo de terceiros: pode travar, consumir memória sem limite ou
cair de forma fatal. Este arquivo roda num processo descartável, com limites do sistema operacional,
e o worker só lê o que ele imprime. Se ele morrer numa página, o worker marca aquela página como
falha e recomeça da seguinte.

REGRAS DESTE ARQUIVO
- Autocontido: não importa nada de `app`. É executado por caminho, com `python -I`.
- Só LÊ o arquivo e escreve NDJSON no stdout (uma linha por evento). Não decide nada: classificar e
  normalizar é trabalho do worker, que é testável sem este subprocesso.
- Coordenadas saem em espaço de EXIBIÇÃO: origem no topo esquerdo, y para baixo, com rotação e
  recorte da página aplicados. O PDFium devolve caixas no espaço bruto do PDF.

Uso: native_extractor.py <kind> <caminho> <memoria_mb> <cpu_s> <max_chars> <paginas_csv>

Eventos: opened | page | page_error | fatal | done
"""

import json
import resource
import sys
import warnings

MAX_IMAGES_PER_PAGE = 2000
MAX_OBJECTS_PER_PAGE = 200_000
INVISIBLE_RENDER_MODES = (3, 7)  # 3 = invisível, 7 = só recorte


def _emit(payload: dict[str, object]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=True, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def _apply_limits(memory_mb: int, cpu_seconds: int) -> None:
    limits = {
        resource.RLIMIT_AS: memory_mb * 1024 * 1024,
        resource.RLIMIT_CPU: cpu_seconds,
        resource.RLIMIT_FSIZE: 0,  # não pode gravar arquivos (o stdout é um pipe e segue livre)
        resource.RLIMIT_CORE: 0,
        resource.RLIMIT_NOFILE: 64,
    }
    for which, value in limits.items():
        resource.setrlimit(which, (value, value))


def _round_box(box: tuple[float, float, float, float]) -> list[float]:
    return [round(v, 2) for v in box]


def _make_to_display(crop_box: tuple[float, float, float, float], rotation: int):  # type: ignore[no-untyped-def]
    """Espaço bruto do PDF (origem embaixo à esquerda) -> exibição (topo esquerdo, y para baixo).

    Validado contra a tinta renderizada em rotações 0/90/180/270, MediaBox deslocado e CropBox
    (tests/unit/test_native_extraction.py). `rotation` é horária, como o /Rotate do PDF.
    """
    bx0, by0, bx1, by1 = crop_box
    width, height = bx1 - bx0, by1 - by0

    def to_display(left: float, bottom: float, right: float, top: float):  # type: ignore[no-untyped-def]
        u0, u1 = left - bx0, right - bx0
        v0, v1 = by1 - top, by1 - bottom  # v0 é a borda de cima
        if rotation == 90:
            return (height - v1, u0, height - v0, u1)
        if rotation == 180:
            return (width - u1, height - v1, width - u0, height - v0)
        if rotation == 270:
            return (v0, width - u1, v1, width - u0)
        return (u0, v0, u1, v1)

    return to_display


def _union(boxes: list[tuple[float, float, float, float]]) -> tuple[float, float, float, float]:
    return (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )


def _page_characters(textpage, count: int) -> list[str]:  # type: ignore[no-untyped-def]
    """Um caractere por índice do PDFium.

    O texto vem em UTF-16: um caractere fora do BMP ocupa dois códigos e desalinharia o texto das
    caixas (que são por índice). Quando os comprimentos divergem, lê-se o código de cada índice.
    """
    import pypdfium2.raw as pdfium_raw

    text = textpage.get_text_range(0, count)
    if len(text) == count:
        return list(text)
    chars = []
    for index in range(count):
        code = pdfium_raw.FPDFText_GetUnicode(textpage.raw, index)
        chars.append(chr(code) if 0 < code <= 0x10FFFF else "")
    return chars


def _build_lines(textpage, chars: list[str], to_display) -> list[dict[str, object]]:  # type: ignore[no-untyped-def]
    """Linhas e palavras a partir das quebras que o próprio PDFium inseriu (\\r\\n)."""
    lines: list[dict[str, object]] = []

    def box_of(index: int):  # type: ignore[no-untyped-def]
        left, bottom, right, top = textpage.get_charbox(index)
        # Quebras de linha e espaços gerados têm caixa de área zero: não entram em nenhuma união.
        return (left, bottom, right, top) if right > left and top > bottom else None

    def close_word(start: int, end: int, words: list, raw_boxes: list) -> None:  # type: ignore[type-arg]
        boxes = [b for b in (box_of(k) for k in range(start, end)) if b is not None]
        if not boxes:
            return
        merged = _union(boxes)
        raw_boxes.append(merged)
        words.append({"text": "".join(chars[start:end]), "bbox": _round_box(to_display(*merged))})

    def close_line(start: int, end: int) -> None:
        words: list[dict[str, object]] = []
        raw_boxes: list[tuple[float, float, float, float]] = []
        word_start = None
        for index in range(start, end + 1):
            char = chars[index] if index < end else " "
            if char.isspace() or char == "":
                if word_start is not None:
                    close_word(word_start, index, words, raw_boxes)
                    word_start = None
            elif word_start is None:
                word_start = index
        if not raw_boxes:
            return
        lines.append(
            {
                "text": "".join(chars[start:end]),
                "bbox": _round_box(to_display(*_union(raw_boxes))),
                "words": words,
            }
        )

    line_start = None
    for index in range(len(chars) + 1):
        char = chars[index] if index < len(chars) else "\n"
        if char in ("\r", "\n"):
            if line_start is not None:
                close_line(line_start, index)
                line_start = None
        elif line_start is None:
            line_start = index
    return lines


def _count_non_space(chars: list[str]) -> int:
    return sum(1 for c in chars if c and not c.isspace())


def _scan_objects(page, textpage, to_display, rotation) -> dict[str, object]:  # type: ignore[no-untyped-def]
    """Imagens (com o espaço dos Forms compostos), vetores e texto invisível."""
    import pypdfium2.raw as pdfium_raw

    images: list[list[float]] = []
    image_pixels: list[list[int] | None] = []
    image_total = 0
    paths = 0
    invisible = 0
    for seen, obj in enumerate(page.get_objects(max_depth=15, textpage=textpage)):
        if seen >= MAX_OBJECTS_PER_PAGE:
            break
        kind = obj.type
        if kind == pdfium_raw.FPDF_PAGEOBJ_PATH:
            paths += 1
        elif kind == pdfium_raw.FPDF_PAGEOBJ_TEXT:
            if pdfium_raw.FPDFTextObj_GetTextRenderMode(obj.raw) in INVISIBLE_RENDER_MODES:
                try:
                    invisible += _count_non_space(list(obj.extract()))
                except Exception:  # noqa: S112 - objeto sem texto legível: não conta
                    continue
        elif kind == pdfium_raw.FPDF_PAGEOBJ_IMAGE:
            try:
                bounds = obj.get_bounds()
                # Dentro de um Form, os limites vêm no espaço local dele. Sobe a cadeia de Forms,
                # do mais interno ao mais externo, para chegar ao espaço da página.
                container = obj.container
                while container is not None:
                    transform = container.get_matrix()
                    bounds = transform.on_rect(*bounds)
                    container = container.container
            except Exception:  # noqa: S112 - imagem sem limites legíveis: ignorada
                continue
            image_total += 1
            if len(images) < MAX_IMAGES_PER_PAGE:
                images.append(_round_box(to_display(*bounds)))
                try:
                    matrix = obj.get_matrix()
                    container = obj.container
                    while container is not None:
                        matrix = matrix.multiply(container.get_matrix())
                        container = container.container
                    a, b, c, d = matrix.a, matrix.b, matrix.c, matrix.d
                    tolerance = max(abs(a), abs(b), abs(c), abs(d)) * 0.001
                    diagonal = abs(b) <= tolerance and abs(c) <= tolerance
                    quarter_turn = abs(a) <= tolerance and abs(d) <= tolerance
                    if not diagonal and not quarter_turn:
                        image_pixels.append(None)
                    else:
                        pixel_width, pixel_height = obj.get_px_size()
                        if quarter_turn != (rotation in (90, 270)):
                            pixel_width, pixel_height = pixel_height, pixel_width
                        image_pixels.append([int(pixel_width), int(pixel_height)])
                except Exception:
                    image_pixels.append(None)
    return {
        "images": images,
        "image_pixels": image_pixels,
        "image_total": image_total,
        "paths": paths,
        "invisible_chars": invisible,
    }


def _extract_pdf(path: str, pages: list[int], max_chars: int) -> int:
    import pypdfium2 as pdfium

    try:
        document = pdfium.PdfDocument(path)
    except pdfium.PdfiumError as exc:
        code = "encrypted_pdf" if "password" in str(exc).lower() else "invalid_file"
        _emit({"event": "fatal", "code": code})
        return 3

    _emit(
        {
            "event": "opened",
            "kind": "pdf",
            "pages": len(document),
            "engine": {
                "name": "pypdfium2",
                "version": f"{pdfium.version.PYPDFIUM_INFO} (pdfium {pdfium.version.PDFIUM_INFO})",
            },
        }
    )
    for number in pages:
        if not 1 <= number <= len(document):
            _emit({"event": "page_error", "page": number, "code": "page_out_of_range"})
            continue
        page = textpage = None
        try:
            page = document[number - 1]
            width, height = page.get_size()
            rotation = page.get_rotation() % 360
            to_display = _make_to_display(page.get_bbox(), rotation)
            textpage = page.get_textpage()
            total = textpage.count_chars()
            chars = _page_characters(textpage, min(total, max_chars))
            payload = {
                "event": "page",
                "page": number,
                "width": round(width, 2),
                "height": round(height, 2),
                "rotation": rotation,
                "unit": "pt",
                "chars": _count_non_space(chars),
                "truncated": total > max_chars,
                "lines": _build_lines(textpage, chars, to_display),
            }
            payload.update(_scan_objects(page, textpage, to_display, rotation))
            _emit(payload)
        except Exception as exc:  # uma página ruim não derruba as outras
            _emit(
                {
                    "event": "page_error",
                    "page": number,
                    "code": "page_failed",
                    "error": type(exc).__name__,
                }
            )
        finally:
            if textpage is not None:
                textpage.close()
            if page is not None:
                page.close()
    return 0


def _extract_image(path: str, pages: list[int]) -> int:
    import PIL
    from PIL import Image

    warnings.simplefilter("error", Image.DecompressionBombWarning)
    try:
        image = Image.open(path)
        frames = int(getattr(image, "n_frames", 1))
    except Exception:
        _emit({"event": "fatal", "code": "invalid_file"})
        return 3
    _emit(
        {
            "event": "opened",
            "kind": "image",
            "pages": frames,
            "engine": {"name": "pillow", "version": str(PIL.__version__)},
        }
    )
    for number in pages:
        if not 1 <= number <= frames:
            _emit({"event": "page_error", "page": number, "code": "page_out_of_range"})
            continue
        try:
            image.seek(number - 1)
            width, height = image.size
        except Exception as exc:
            _emit(
                {
                    "event": "page_error",
                    "page": number,
                    "code": "page_failed",
                    "error": type(exc).__name__,
                }
            )
            continue
        # Um arquivo de imagem é, por definição, uma página inteira de raster, sem camada de texto.
        _emit(
            {
                "event": "page", "page": number, "width": width, "height": height, "rotation": 0,
                "unit": "px", "chars": 0, "truncated": False, "lines": [],
                "images": [[0.0, 0.0, float(width), float(height)]], "image_total": 1,
                "paths": 0, "invisible_chars": 0,
            }
        )  # fmt: skip
    return 0


def main(argv: list[str]) -> int:
    kind, path, memory_mb, cpu_s, max_chars, pages_csv = argv
    _apply_limits(int(memory_mb), int(cpu_s))
    pages = [int(p) for p in pages_csv.split(",") if p]
    code = (
        _extract_pdf(path, pages, int(max_chars)) if kind == "pdf" else _extract_image(path, pages)
    )
    if code == 0:
        _emit({"event": "done"})
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
