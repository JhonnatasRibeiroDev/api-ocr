import base64
import json
import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.domain.users import UserRole
from app.security.tokens import (
    JWT_ALGORITHM,
    TokenError,
    create_access_token,
    decode_access_token,
    generate_api_key,
    generate_refresh_token,
    hash_token,
    parse_api_key,
)
from tests.conftest import TEST_JWT_SECRET, make_settings

USER_ID = uuid.uuid4()


def _b64(data: dict[str, object]) -> str:
    return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()


class TestAccessToken:
    def test_round_trip(self) -> None:
        settings = make_settings()
        token, expires_in = create_access_token(settings, USER_ID, UserRole.ADMIN)
        claims = decode_access_token(settings, token)
        assert claims.user_id == USER_ID
        assert claims.role is UserRole.ADMIN
        assert expires_in == settings.access_token_ttl_minutes * 60

    def test_expired_token_is_rejected(self) -> None:
        settings = make_settings()
        long_ago = datetime.now(UTC) - timedelta(hours=2)
        token, _ = create_access_token(settings, USER_ID, UserRole.USER, now=long_ago)
        with pytest.raises(TokenError):
            decode_access_token(settings, token)

    def test_token_signed_with_another_secret_is_rejected(self) -> None:
        other = make_settings(jwt_secret="outro-segredo-com-mais-de-trinta-e-dois-chars")
        token, _ = create_access_token(other, USER_ID, UserRole.USER)
        with pytest.raises(TokenError):
            decode_access_token(make_settings(), token)

    def test_tampered_payload_is_rejected(self) -> None:
        settings = make_settings()
        token, _ = create_access_token(settings, USER_ID, UserRole.USER)
        header, _payload, signature = token.split(".")
        forged = _b64(
            {"sub": str(USER_ID), "role": "admin", "type": "access", "exp": 9999999999, "iat": 1}
        )
        with pytest.raises(TokenError):
            decode_access_token(settings, f"{header}.{forged}.{signature}")

    def test_alg_none_is_rejected(self) -> None:
        """Ataque clássico: token sem assinatura declarando alg=none."""
        header = _b64({"alg": "none", "typ": "JWT"})
        payload = _b64(
            {"sub": str(USER_ID), "role": "admin", "type": "access", "exp": 9999999999, "iat": 1}
        )
        with pytest.raises(TokenError):
            decode_access_token(make_settings(), f"{header}.{payload}.")

    @pytest.mark.filterwarnings("ignore:The HMAC key is:jwt.warnings.InsecureKeyLengthWarning")
    def test_a_different_hmac_algorithm_is_rejected(self) -> None:
        """Só HS256 é aceito, mesmo com o segredo correto (sem confusão de algoritmo)."""
        payload = {
            "sub": str(USER_ID),
            "role": "user",
            "type": "access",
            "iat": datetime.now(UTC),
            "exp": datetime.now(UTC) + timedelta(minutes=5),
        }
        token = jwt.encode(payload, TEST_JWT_SECRET, algorithm="HS512")
        assert JWT_ALGORITHM == "HS256"
        with pytest.raises(TokenError):
            decode_access_token(make_settings(), token)

    @pytest.mark.parametrize("missing", ["exp", "sub", "iat"])
    def test_required_claims_must_be_present(self, missing: str) -> None:
        payload: dict[str, object] = {
            "sub": str(USER_ID),
            "role": "user",
            "type": "access",
            "iat": datetime.now(UTC),
            "exp": datetime.now(UTC) + timedelta(minutes=5),
        }
        del payload[missing]
        token = jwt.encode(payload, TEST_JWT_SECRET, algorithm=JWT_ALGORITHM)
        with pytest.raises(TokenError):
            decode_access_token(make_settings(), token)

    def test_a_token_of_another_type_is_rejected(self) -> None:
        payload = {
            "sub": str(USER_ID),
            "role": "user",
            "type": "refresh",
            "iat": datetime.now(UTC),
            "exp": datetime.now(UTC) + timedelta(minutes=5),
        }
        token = jwt.encode(payload, TEST_JWT_SECRET, algorithm=JWT_ALGORITHM)
        with pytest.raises(TokenError):
            decode_access_token(make_settings(), token)

    @pytest.mark.parametrize("garbage", ["", "abc", "a.b.c", "....", "Bearer x", "x" * 5000])
    def test_garbage_is_rejected(self, garbage: str) -> None:
        with pytest.raises(TokenError):
            decode_access_token(make_settings(), garbage)


class TestOpaqueTokens:
    def test_refresh_tokens_are_unique_and_long(self) -> None:
        tokens = {generate_refresh_token() for _ in range(200)}
        assert len(tokens) == 200
        assert all(len(t) >= 43 for t in tokens)  # 256 bits em base64url

    def test_hash_is_deterministic_and_does_not_reveal_the_token(self) -> None:
        token = generate_refresh_token()
        assert hash_token(token) == hash_token(token)
        assert token not in hash_token(token)
        assert len(hash_token(token)) == 64


class TestApiKeys:
    def test_generated_key_parses_back_to_its_prefix_and_hash(self) -> None:
        new = generate_api_key()
        parsed = parse_api_key(new.secret)
        assert parsed == (new.prefix, new.key_hash)
        assert new.secret.startswith(f"ocr_{new.prefix}_")

    def test_the_stored_hash_is_not_the_key(self) -> None:
        new = generate_api_key()
        assert new.secret not in new.key_hash
        assert new.key_hash == hash_token(new.secret)

    def test_keys_are_unique(self) -> None:
        assert len({generate_api_key().secret for _ in range(200)}) == 200

    @pytest.mark.parametrize(
        "bad",
        [
            "",
            "ocr_",
            "ocr_12345678_curto",
            "xxx_12345678_" + "a" * 43,
            "ocr_1234567_" + "a" * 43,  # prefixo curto
            "ocr_ZZZZZZZZ_" + "a" * 43,  # prefixo não hexadecimal
            "ocr_12345678_" + "a" * 42,
            "ocr_12345678_" + "a" * 44,
            "ocr_12345678_" + "a" * 43 + "\n",
            " ocr_12345678_" + "a" * 43,
        ],
    )
    def test_malformed_keys_are_rejected_before_any_database_access(self, bad: str) -> None:
        assert parse_api_key(bad) is None
