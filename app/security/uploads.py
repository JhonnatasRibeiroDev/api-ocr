"""Validação de uploads: tipo por assinatura, nome saneado e opções de processamento."""

import re
import unicodedata
from dataclasses import dataclass
from pathlib import PurePosixPath

from app.core.errors import Unprocessable, UnsupportedMediaType


@dataclass(frozen=True)
class FileKind:
    name: str
    mime: str
    extensions: frozenset[str]


KINDS: dict[str, FileKind] = {
    "pdf": FileKind("pdf", "application/pdf", frozenset({".pdf"})),
    "png": FileKind("png", "image/png", frozenset({".png"})),
    "jpeg": FileKind("jpeg", "image/jpeg", frozenset({".jpg", ".jpeg"})),
    "tiff": FileKind("tiff", "image/tiff", frozenset({".tif", ".tiff"})),
}

# Quantos bytes iniciais bastam para reconhecer a assinatura.
SNIFF_BYTES = 16

_GENERIC_MIMES = frozenset({"", "application/octet-stream", "binary/octet-stream"})


def detect_kind(header: bytes) -> str | None:
    """Reconhece o tipo pela assinatura. Só o que o pipeline sabe processar."""
    if header.startswith(b"%PDF-"):
        return "pdf"
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if header.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if header.startswith((b"II*\x00", b"MM\x00*")):  # BigTIFF (II+) é rejeitado de propósito
        return "tiff"
    return None


def sanitize_filename(raw: str | None) -> str:
    """Nome só para exibição e download: sem caminho, sem controle, com tamanho limitado."""
    name = unicodedata.normalize("NFC", raw or "")
    name = name.replace("\\", "/")
    name = PurePosixPath(name).name  # descarta qualquer diretório ("../../etc/passwd" -> "passwd")
    name = "".join(ch for ch in name if unicodedata.category(ch) not in {"Cc", "Cf", "Cs", "Co"})
    name = re.sub(r'[<>:"|?*]', "_", name).strip(" .")
    # 255 bytes é o limite de nome nos sistemas de arquivos comuns.
    while len(name.encode()) > 255:
        name = name[:-1]
    return name or "documento"


def validate_declared_type(kind: str, content_type: str | None, filename: str | None) -> None:
    """Rejeita arquivo cujo conteúdo contradiz o que o cliente declarou (disfarce)."""
    expected = KINDS[kind]
    declared = (content_type or "").split(";")[0].strip().lower()
    if declared not in _GENERIC_MIMES and declared != expected.mime:
        raise UnsupportedMediaType(
            f"O conteúdo é {expected.mime}, mas o tipo declarado foi {declared}.",
            code="content_type_mismatch",
        )
    suffix = PurePosixPath((filename or "").replace("\\", "/")).suffix.lower()
    if suffix and suffix not in expected.extensions:
        raise UnsupportedMediaType(
            f"A extensão {suffix} não corresponde ao conteúdo ({expected.mime}).",
            code="extension_mismatch",
        )


# [0-9] e não \d: em str, \d casa dígitos Unicode (largura total U+FF11, arábico-índico U+0663).
_PAGES_PATTERN = re.compile(r"[0-9]{1,6}(-[0-9]{1,6})?(,[0-9]{1,6}(-[0-9]{1,6})?)*")
MAX_PAGE_SPEC_ITEMS = 100


def parse_page_spec(spec: str, page_count: int) -> list[int]:
    """Converte "1-3,5" em [1, 2, 3, 5], validando contra o total de páginas."""
    if not _PAGES_PATTERN.fullmatch(spec):
        raise Unprocessable(
            "Formato de páginas inválido. Use, por exemplo, 1-3,5.", code="invalid_pages"
        )
    pages: set[int] = set()
    parts = spec.split(",")
    if len(parts) > MAX_PAGE_SPEC_ITEMS:
        raise Unprocessable("Itens demais na seleção de páginas.", code="invalid_pages")
    for part in parts:
        start_text, _, end_text = part.partition("-")
        start, end = int(start_text), int(end_text or start_text)
        if start < 1 or end < start:
            raise Unprocessable(f"Intervalo de páginas inválido: {part}.", code="invalid_pages")
        if end > page_count:
            raise Unprocessable(
                f"A página {end} não existe: o documento tem {page_count}.", code="invalid_pages"
            )
        pages.update(range(start, end + 1))
    return sorted(pages)
