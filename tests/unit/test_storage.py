import hashlib
import io
import os
import time
from pathlib import Path

import pytest

from app.storage.base import InvalidKeyError, ObjectNotFoundError, TooLargeError
from app.storage.local import STAGING_DIR, LocalStorage

GOOD_KEY = "documents/3f2c1d9e-0000-4000-8000-000000000001/original"


@pytest.fixture
def storage(tmp_path: Path) -> LocalStorage:
    return LocalStorage(tmp_path / "root")


def _all_files(root: Path) -> set[str]:
    return {str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()}


class TestKeySafety:
    @pytest.mark.parametrize(
        "key",
        [
            "../escape",
            "documents/../../etc/passwd",
            "/etc/passwd",
            "documents//original",
            "documents/./original",
            f"{STAGING_DIR}/abc",
            "documents/.hidden",
            "Documents/Original",  # só minúsculas
            "documents/with space",
            "documents/x\x00y",
            "documents/..%2f..%2fetc",
            "a/b/c/d/e",  # profundidade máxima
            "",
            "documents/" + "a" * 100,
            "documents\\original",
        ],
    )
    def test_hostile_keys_are_rejected_everywhere(self, storage: LocalStorage, key: str) -> None:
        for operation in (storage.exists, storage.open, storage.delete):
            with pytest.raises(InvalidKeyError):
                operation(key)

    def test_a_symlink_pointing_outside_the_root_cannot_be_read(
        self, storage: LocalStorage, tmp_path: Path
    ) -> None:
        secret = tmp_path / "segredo.txt"
        secret.write_text("conteúdo fora da raiz")
        (storage.root / "documents").mkdir()
        (storage.root / "documents" / "link").symlink_to(secret)
        with pytest.raises(InvalidKeyError):
            storage.open("documents/link")


class TestStageAndCommit:
    def test_stage_computes_size_and_sha256(self, storage: LocalStorage) -> None:
        data = os.urandom(3 * 1024 * 1024 + 17)
        staged = storage.stage(io.BytesIO(data), max_bytes=10 * 1024 * 1024)
        assert staged.size == len(data)
        assert staged.sha256 == hashlib.sha256(data).hexdigest()
        assert staged.path.read_bytes() == data

    def test_commit_publishes_atomically_and_removes_the_staged_file(
        self, storage: LocalStorage
    ) -> None:
        staged = storage.stage(io.BytesIO(b"conteudo"), 100)
        storage.commit(staged, GOOD_KEY)
        assert not staged.path.exists()
        assert storage.open(GOOD_KEY).read() == b"conteudo"
        assert _all_files(storage.root) == {GOOD_KEY}

    def test_files_are_private_to_the_owner(self, storage: LocalStorage) -> None:
        storage.commit(storage.stage(io.BytesIO(b"x"), 10), GOOD_KEY)
        path = storage.root / GOOD_KEY
        assert path.stat().st_mode & 0o777 == 0o600
        assert path.parent.stat().st_mode & 0o777 == 0o700

    def test_size_limit_aborts_and_leaves_no_residue(self, storage: LocalStorage) -> None:
        with pytest.raises(TooLargeError):
            storage.stage(io.BytesIO(b"x" * 101), max_bytes=100)
        assert _all_files(storage.root) == set()

    def test_exact_limit_is_accepted(self, storage: LocalStorage) -> None:
        assert storage.stage(io.BytesIO(b"x" * 100), max_bytes=100).size == 100

    def test_discard_is_idempotent(self, storage: LocalStorage) -> None:
        staged = storage.stage(io.BytesIO(b"x"), 10)
        storage.discard(staged)
        storage.discard(staged)
        assert _all_files(storage.root) == set()

    def test_stream_error_midway_leaves_no_residue(self, storage: LocalStorage) -> None:
        class Broken(io.BytesIO):
            def read(self, size: int | None = -1) -> bytes:
                raise OSError("conexão caiu")

        with pytest.raises(OSError, match="conexão caiu"):
            storage.stage(Broken(), 100)
        assert _all_files(storage.root) == set()


class TestReadDelete:
    def test_open_missing_object(self, storage: LocalStorage) -> None:
        with pytest.raises(ObjectNotFoundError):
            storage.open(GOOD_KEY)

    def test_iter_chunks_reassembles_the_file(self, storage: LocalStorage) -> None:
        data = os.urandom(200_000)
        storage.commit(storage.stage(io.BytesIO(data), 10**6), GOOD_KEY)
        assert b"".join(storage.iter_chunks(GOOD_KEY, chunk_size=4096)) == data

    def test_delete_removes_file_and_empty_folder_but_never_the_root(
        self, storage: LocalStorage
    ) -> None:
        storage.commit(storage.stage(io.BytesIO(b"x"), 10), GOOD_KEY)
        storage.delete(GOOD_KEY)
        assert not storage.exists(GOOD_KEY)
        assert not (storage.root / GOOD_KEY).parent.exists()
        assert storage.root.is_dir()

    def test_delete_is_idempotent(self, storage: LocalStorage) -> None:
        storage.delete(GOOD_KEY)
        storage.delete(GOOD_KEY)


def test_purge_stale_staging_removes_only_old_files(storage: LocalStorage) -> None:
    old = storage.stage(io.BytesIO(b"velho"), 10)
    fresh = storage.stage(io.BytesIO(b"novo"), 10)
    two_hours_ago = time.time() - 7200
    os.utime(old.path, (two_hours_ago, two_hours_ago))

    assert storage.purge_stale_staging(max_age_seconds=3600) == 1
    assert not old.path.exists()
    assert fresh.path.exists()


class TestLocalPath:
    def test_yields_the_real_file_for_reading_without_copying(self, storage: LocalStorage) -> None:
        storage.commit(storage.stage(io.BytesIO(b"%PDF-1.4 conteudo"), 100), GOOD_KEY)
        with storage.local_path(GOOD_KEY) as path:
            assert path.is_absolute()
            assert path.read_bytes() == b"%PDF-1.4 conteudo"
            assert path.is_relative_to(storage.root)
        assert storage.exists(GOOD_KEY)  # sair do bloco não apaga o original

    def test_missing_object_is_object_not_found(self, storage: LocalStorage) -> None:
        with pytest.raises(ObjectNotFoundError), storage.local_path(GOOD_KEY):
            pytest.fail("não deveria entrar no bloco")

    @pytest.mark.parametrize("key", ["../escape", "/etc/passwd", f"{STAGING_DIR}/abc"])
    def test_hostile_keys_are_rejected(self, storage: LocalStorage, key: str) -> None:
        with pytest.raises(InvalidKeyError), storage.local_path(key):
            pytest.fail("não deveria entrar no bloco")
