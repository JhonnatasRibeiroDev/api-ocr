"""Gera arquivos de entrada para os testes: válidos e hostis."""

import hashlib
import io
import struct
import zlib
from pathlib import Path

from PIL import Image

REAL_PDF = Path(__file__).parent / "fixtures" / "documents" / "diario-assembleia-pi-2014-03-21.pdf"


def make_pdf(pages: int = 1, width: float = 612, height: float = 792, marker: str = "") -> bytes:
    """PDF mínimo e válido. `marker` torna o conteúdo (e o SHA-256) único."""
    kids = " ".join(f"{3 + i} 0 R" for i in range(pages))
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {pages} >>",
        *[
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width} {height}] >>"
            for _ in range(pages)
        ],
    ]
    out = b"%PDF-1.4\n%" + marker.encode() + b"\n"
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode() + b"0000000000 65535 f \n"
    out += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return out


def make_encrypted_pdf(password: str = "segredo") -> bytes:  # noqa: S107
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(make_pdf(marker="enc"))))
    writer.encrypt(password)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def _image_bytes(fmt: str, width: int, height: int, marker: str, **save_kwargs: object) -> bytes:
    seed = hashlib.sha256(marker.encode()).digest()
    image = Image.new("RGB", (width, height), (seed[0], seed[1], seed[2]))
    buffer = io.BytesIO()
    image.save(buffer, format=fmt, **save_kwargs)
    return buffer.getvalue()


def make_png(width: int = 20, height: int = 20, marker: str = "") -> bytes:
    return _image_bytes("PNG", width, height, marker)


def make_jpeg(width: int = 20, height: int = 20, marker: str = "") -> bytes:
    return _image_bytes("JPEG", width, height, marker)


def make_tiff(width: int = 20, height: int = 20, marker: str = "", frames: int = 1) -> bytes:
    seed = hashlib.sha256(marker.encode()).digest()
    images = [
        Image.new("RGB", (width, height), (seed[0], seed[1], seed[i + 2])) for i in range(frames)
    ]
    buffer = io.BytesIO()
    images[0].save(buffer, format="TIFF", save_all=True, append_images=images[1:])
    return buffer.getvalue()


def make_png_bomb(width: int, height: int) -> bytes:
    """PNG cinza `width x height` de zeros: poucos KB comprimidos, muita memória quando aberto."""

    def chunk(tag: bytes, data: bytes) -> bytes:
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    compressor = zlib.compressobj(9)
    row = b"\x00" * (width + 1)  # filtro 0 + pixels zerados
    idat = b"".join(compressor.compress(row) for _ in range(height)) + compressor.flush()
    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")
    )
