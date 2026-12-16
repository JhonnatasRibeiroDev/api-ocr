"""Armazenamento em filesystem local. Ver docs/adr/0007."""

import contextlib
import hashlib
import os
import re
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import BinaryIO

from app.storage.base import (
    InvalidKeyError,
    ObjectNotFoundError,
    StagedObject,
    TooLargeError,
)

# Cada segmento: minúsculas, dígitos, ponto, hífen, sublinhado; sem começar por ponto.
_SEGMENT = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}(\.[a-z0-9]{1,16})?")
MAX_SEGMENTS = 4
STAGING_DIR = ".incoming"
_CHUNK = 1024 * 1024


class LocalStorage:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()
        self._staging = self._root / STAGING_DIR
        self._root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._staging.mkdir(mode=0o700, exist_ok=True)

    @property
    def root(self) -> Path:
        return self._root

    # ------------------------------------------------------------------ chaves
    def _path_for(self, key: str) -> Path:
        segments = key.split("/")
        if not 1 <= len(segments) <= MAX_SEGMENTS or not all(
            _SEGMENT.fullmatch(segment) for segment in segments
        ):
            raise InvalidKeyError("chave de storage inválida")
        path = (self._root.joinpath(*segments)).resolve()
        # Defesa em profundidade: mesmo com a chave validada, o caminho final fica sob a raiz
        # e fora da área de staging.
        if not path.is_relative_to(self._root) or path.is_relative_to(self._staging):
            raise InvalidKeyError("chave de storage fora da raiz")
        return path

    # ----------------------------------------------------------------- escrita
    def stage(self, stream: BinaryIO, max_bytes: int) -> StagedObject:
        target = self._staging / uuid.uuid4().hex
        digest = hashlib.sha256()
        size = 0
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, "wb") as out:
                while chunk := stream.read(_CHUNK):
                    size += len(chunk)
                    if size > max_bytes:
                        raise TooLargeError(max_bytes)
                    digest.update(chunk)
                    out.write(chunk)
        except BaseException:
            target.unlink(missing_ok=True)
            raise
        return StagedObject(path=target, size=size, sha256=digest.hexdigest())

    def commit(self, staged: StagedObject, key: str) -> None:
        destination = self._path_for(key)
        destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.replace(staged.path, destination)  # mesmo filesystem: atômico

    def discard(self, staged: StagedObject) -> None:
        staged.path.unlink(missing_ok=True)

    def purge_stale_staging(self, max_age_seconds: int = 3600) -> int:
        """Remove restos de uploads interrompidos (processo morto no meio da cópia)."""
        removed = 0
        cutoff = time.time() - max_age_seconds
        for entry in self._staging.iterdir():
            with contextlib.suppress(OSError):
                if entry.is_file() and entry.stat().st_mtime < cutoff:
                    entry.unlink()
                    removed += 1
        return removed

    # ----------------------------------------------------------------- leitura
    def open(self, key: str) -> BinaryIO:
        try:
            return self._path_for(key).open("rb")
        except FileNotFoundError:
            raise ObjectNotFoundError(key) from None

    def iter_chunks(self, key: str, chunk_size: int = 64 * 1024) -> Iterator[bytes]:
        with self.open(key) as handle:
            while chunk := handle.read(chunk_size):
                yield chunk

    @contextlib.contextmanager
    def local_path(self, key: str) -> Iterator[Path]:
        path = self._path_for(key)
        if not path.is_file():
            raise ObjectNotFoundError(key)
        yield path  # o arquivo já está em disco local: nada a copiar nem a limpar

    def exists(self, key: str) -> bool:
        return self._path_for(key).is_file()

    def delete(self, key: str) -> None:
        path = self._path_for(key)
        path.unlink(missing_ok=True)
        # Remove a pasta do documento quando esvaziar, sem tocar em nada acima da raiz.
        with contextlib.suppress(OSError):
            if path.parent != self._root:
                path.parent.rmdir()
