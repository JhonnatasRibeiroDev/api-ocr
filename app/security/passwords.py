"""Hash e verificação de senhas com argon2id (pwdlib)."""

from functools import lru_cache

from pwdlib import PasswordHash

MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 128


@lru_cache
def _hasher() -> PasswordHash:
    return PasswordHash.recommended()


def hash_password(password: str) -> str:
    return _hasher().hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return _hasher().verify(password, password_hash)


@lru_cache
def _dummy_hash() -> str:
    return hash_password("senha-descartavel-para-igualar-tempo")


def burn_password_time(password: str) -> None:
    """Gasta o mesmo tempo de uma verificação real.

    Chamado quando o e-mail não existe: sem isso, a resposta mais rápida revelaria quais e-mails
    têm conta (enumeração de usuários por tempo).
    """
    verify_password(password, _dummy_hash())
