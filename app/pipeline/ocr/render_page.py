"""Renderizador descartável: invocado com python -I, emite PNG no stdout.

O arquivo original é aberto apenas neste processo com limites de memória e CPU. O recorte usa
coordenadas de exibição, em pontos no PDF e pixels para imagens.
"""

import resource
import sys


def main() -> None:
    kind, path, number, dpi, width, height, x0, y0, x1, y1, memory, pixels = sys.argv[1:]
    memory_bytes = int(memory) * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (memory_bytes, memory_bytes))
    resource.setrlimit(resource.RLIMIT_CPU, (60, 60))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if kind == "pdf":
        import pypdfium2 as pdfium

        doc = pdfium.PdfDocument(path)
        page = doc[int(number) - 1]
        scale = int(dpi) / 72
        if float(width) * float(height) * scale * scale > int(pixels):
            raise ValueError("render exceeds pixel limit")
        bitmap = page.render(scale=scale)
        image = bitmap.to_pil().convert("RGB")
    else:
        from PIL import Image

        source = Image.open(path)
        source.seek(int(number) - 1)
        if source.width * source.height > int(pixels):
            raise ValueError("image exceeds pixel limit")
        image = source.convert("RGB")
    sx = image.width / float(width)
    sy = image.height / float(height)
    image.crop(
        (
            int(float(x0) * sx),
            int(float(y0) * sy),
            int(float(x1) * sx + 0.999),
            int(float(y1) * sy + 0.999),
        )
    ).save(sys.stdout.buffer, format="PNG")


if __name__ == "__main__":
    main()
