import hashlib
import io
from pathlib import Path

import pytest

from app.services.integrity import IntegrityCheckError, verify_original
from app.storage.local import LocalStorage

CONTENT = b"%PDF-1.4\nconteudo do original\n"


@pytest.fixture
def storage(tmp_path: Path) -> LocalStorage:
    return LocalStorage(tmp_path / "storage")


def store(storage: LocalStorage, content: bytes = CONTENT) -> str:
    staged = storage.stage(io.BytesIO(content), 10_000)
    key = "documents/00000000-0000-4000-8000-000000000001/original"
    storage.commit(staged, key)
    return key


def sha(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def test_an_intact_original_passes(storage: LocalStorage) -> None:
    key = store(storage)
    stage = verify_original(storage, key=key, sha256=sha(CONTENT), size_bytes=len(CONTENT))
    assert stage["name"] == "integrity_check"
    assert stage["status"] == "completed"
    assert stage["duration_ms"] >= 0


def test_a_missing_original_is_reported(storage: LocalStorage) -> None:
    with pytest.raises(IntegrityCheckError) as raised:
        verify_original(
            storage,
            key="documents/00000000-0000-4000-8000-000000000009/original",
            sha256=sha(CONTENT),
            size_bytes=len(CONTENT),
        )
    assert raised.value.code == "original_missing"


@pytest.mark.parametrize(
    ("sha_of", "size_delta"),
    [(b"outro conteudo", 0), (CONTENT, 1), (CONTENT, -1)],
    ids=["wrong-hash", "size-too-big", "size-too-small"],
)
def test_any_divergence_is_an_integrity_mismatch(
    storage: LocalStorage, sha_of: bytes, size_delta: int
) -> None:
    key = store(storage)
    with pytest.raises(IntegrityCheckError) as raised:
        verify_original(storage, key=key, sha256=sha(sha_of), size_bytes=len(CONTENT) + size_delta)
    assert raised.value.code == "integrity_mismatch"
