"""PDFs escritos à mão para os testes de extração: cada um exercita UMA propriedade do arquivo.

Não são "mocks": são arquivos PDF reais, lidos pelo PDFium de verdade. Escrevê-los à mão é o que
permite saber de antemão onde cada coisa está (rotação, recorte, Forms, texto invisível...).
"""

import io

from PIL import Image

Box = tuple[float, float, float, float]


def build_pdf(objects: list[bytes]) -> bytes:
    """Monta um PDF com tabela xref. `objects[0]` é o objeto 1 (o catálogo)."""
    out = b"%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref,
    )
    return out


def stream_object(entries: bytes, data: bytes) -> bytes:
    return b"<< " + entries + b" /Length %d >>\nstream\n" % len(data) + data + b"\nendstream"


def _num(values: Box | tuple[float, ...]) -> str:
    return " ".join(f"{v:g}" for v in values)


HELVETICA = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
LETTER = (0.0, 0.0, 612.0, 792.0)


def text_pdf(
    text: str = "HELLO",
    *,
    rotate: int = 0,
    media: Box = LETTER,
    crop: Box | None = None,
    font_size: float = 36,
    origin: tuple[float, float] = (100, 600),
    render_mode: int = 0,
) -> bytes:
    """Uma página com `text` em Helvetica, com a linha de base em `origin` (espaço do PDF)."""
    content = (
        f"BT /F1 {font_size:g} Tf {render_mode} Tr {origin[0]:g} {origin[1]:g} Td ({text}) Tj ET"
    ).encode()
    page = (
        f"<< /Type /Page /Parent 2 0 R /MediaBox [{_num(media)}] "
        + (f"/CropBox [{_num(crop)}] " if crop else "")
        + f"/Rotate {rotate} /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>"
    ).encode()
    return build_pdf(
        [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            page,
            stream_object(b"", content),
            HELVETICA,
        ]
    )


def jpeg_bytes(
    width: int = 40, height: int = 40, color: tuple[int, int, int] = (20, 20, 20)
) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buffer, "JPEG")
    return buffer.getvalue()


def _jpeg_object(data: bytes, width: int, height: int) -> bytes:
    return stream_object(
        b"/Type /XObject /Subtype /Image /ColorSpace /DeviceRGB /BitsPerComponent 8 "
        b"/Filter /DCTDecode /Width %d /Height %d" % (width, height),
        data,
    )


_FORM_PAGE = (
    b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
    b"/Resources << /XObject << /Fm1 5 0 R >> >> /Contents 4 0 R >>"
)
_CATALOG = b"<< /Type /Catalog /Pages 2 0 R >>"
_PAGES = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"


def form_image_pdf(layout: str) -> tuple[bytes, Box]:
    """Imagem dentro de Form XObject(s). Devolve o PDF e onde a imagem DEVE aparecer na exibição
    (x0, y0, x1, y1; origem no topo esquerdo, página de 612x792).

    Dentro de um Form, os limites da imagem são locais ao Form: sem compor as matrizes dos Forms
    a caixa sai no lugar errado.
    """
    jpeg = _jpeg_object(jpeg_bytes(), 40, 40)
    if layout == "translated":  # Form deslocado em (200, 300); imagem 100x50 na origem do Form
        objects = [
            _CATALOG,
            _PAGES,
            _FORM_PAGE,
            stream_object(b"", b"q 1 0 0 1 200 300 cm /Fm1 Do Q"),
            stream_object(
                b"/Type /XObject /Subtype /Form /BBox [0 0 100 50] "
                b"/Resources << /XObject << /Im1 6 0 R >> >>",
                b"q 100 0 0 50 0 0 cm /Im1 Do Q",
            ),
            jpeg,
        ]
        return build_pdf(objects), (200, 442, 300, 492)
    if layout == "nested":  # Fm1 (escala 2x em 100,200) -> Fm2 (desloca 10,20) -> imagem 50x30
        objects = [
            _CATALOG,
            _PAGES,
            _FORM_PAGE,
            stream_object(b"", b"q 2 0 0 2 100 200 cm /Fm1 Do Q"),
            stream_object(
                b"/Type /XObject /Subtype /Form /BBox [0 0 200 200] "
                b"/Resources << /XObject << /Fm2 7 0 R >> >>",
                b"q 1 0 0 1 10 20 cm /Fm2 Do Q",
            ),
            jpeg,
            stream_object(
                b"/Type /XObject /Subtype /Form /BBox [0 0 200 200] "
                b"/Resources << /XObject << /Im1 6 0 R >> >>",
                b"q 50 0 0 30 0 0 cm /Im1 Do Q",
            ),
        ]
        return build_pdf(objects), (120, 492, 220, 552)
    if layout == "rotated":  # Form girado 90 graus: (x, y) -> (400 - y, 300 + x)
        objects = [
            _CATALOG,
            _PAGES,
            _FORM_PAGE,
            stream_object(b"", b"q 0 1 -1 0 400 300 cm /Fm1 Do Q"),
            stream_object(
                b"/Type /XObject /Subtype /Form /BBox [0 0 100 50] "
                b"/Resources << /XObject << /Im1 6 0 R >> >>",
                b"q 100 0 0 50 0 0 cm /Im1 Do Q",
            ),
            jpeg,
        ]
        return build_pdf(objects), (350, 392, 400, 492)
    raise ValueError(layout)


def image_page_pdf(
    jpeg: bytes,
    image_size: tuple[int, int],
    *,
    page: tuple[float, float],
    invisible_text: str | None = None,
) -> bytes:
    """Página inteira ocupada por uma imagem (um scan), com texto invisível por cima se pedido.

    O texto invisível (modo de renderização 3) é o que um OCR de terceiros deixa num PDF
    "pesquisável".
    """
    width, height = page
    content = f"q {width:g} 0 0 {height:g} 0 0 cm /Im1 Do Q".encode()
    resources = b"/XObject << /Im1 6 0 R >> "
    if invisible_text is not None:
        content += f" BT /F1 12 Tf 3 Tr 40 {height - 60:g} Td ({invisible_text}) Tj ET".encode()
        resources += b"/Font << /F1 5 0 R >>"
    page_obj = (
        f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width:g} {height:g}] ".encode()
        + b"/Resources << "
        + resources
        + b" >> /Contents 4 0 R >>"
    )
    return build_pdf(
        [
            _CATALOG,
            _PAGES,
            page_obj,
            stream_object(b"", content),
            HELVETICA,
            _jpeg_object(jpeg, *image_size),
        ]
    )


def vector_only_pdf(paths: int = 80) -> bytes:
    """Só desenhos: `paths` retângulos, nenhum texto nem imagem (texto convertido em curvas)."""
    content = "\n".join(
        f"{20 + (i % 10) * 50} {20 + (i // 10) * 50} 30 30 re S" for i in range(paths)
    ).encode()
    return build_pdf(
        [
            _CATALOG,
            _PAGES,
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >>",
            stream_object(b"", content),
        ]
    )
