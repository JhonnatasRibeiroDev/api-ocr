"""Interface de armazenamento. Trabalha com CHAVES geradas pelo servidor, nunca com caminhos."""

from collections.abc import Iterator
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Protocol


class StorageError(Exception):
    pass


class ObjectNotFoundError(StorageError):
    pass


class InvalidKeyError(StorageError):
    pass


class TooLargeError(StorageError):
    def __init__(self, limit: int) -> None:
        super().__init__(f"o arquivo excede {limit} bytes")
        self.limit = limit


@dataclass(frozen=True)
class StagedObject:
    """Arquivo recebido, ainda não publicado. `path` é local para o inspetor poder lê-lo."""

    path: Path
    size: int
    sha256: str


class Storage(Protocol):
    def stage(self, stream: BinaryIO, max_bytes: int) -> StagedObject:
        """Copia o fluxo para uma área temporária, calculando tamanho e SHA-256."""
        ...

    def commit(self, staged: StagedObject, key: str) -> None:
        """Publica o arquivo da área temporária sob `key`, de forma atômica."""
        ...

    def discard(self, staged: StagedObject) -> None: ...

    def open(self, key: str) -> BinaryIO: ...

    def iter_chunks(self, key: str, chunk_size: int = 64 * 1024) -> Iterator[bytes]: ...

    def local_path(self, key: str) -> AbstractContextManager[Path]:
        """Caminho local do objeto, válido só dentro do bloco `with`, para leitura.

        Quem processa o arquivo com uma biblioteca nativa (PDFium) precisa de um caminho. O
        armazenamento local entrega o próprio arquivo; um remoto baixaria para um temporário e o
        apagaria ao sair do bloco. Levanta `ObjectNotFoundError` se a chave não existe.
        """
        ...

    def exists(self, key: str) -> bool: ...

    def delete(self, key: str) -> None: ...
