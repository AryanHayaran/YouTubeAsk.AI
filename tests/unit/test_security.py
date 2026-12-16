from datetime import timedelta

import pytest

from app.core.exceptions import AppException
from app.core.security import Security


def test_password_hashing_and_verification() -> None:
    """Security hashes passwords and verifies matching plain-text passwords."""
    plain = "StrongPassword123"
    hashed = Security.hash_password(plain)

    assert hashed != plain
    assert Security.verify_password(plain, hashed) is True
    assert Security.verify_password("WrongPassword", hashed) is False


def test_create_and_decode_access_token() -> None:
    """Security creates a valid JWT that decodes back to the expected subject."""
    token = Security.create_access_token(subject="user-123")
    payload = Security.decode_access_token(token)

    assert payload["sub"] == "user-123"


def test_expired_token_raises_unauthorized() -> None:
    """Expired JWT raises AppException 401 UNAUTHORIZED."""
    token = Security.create_access_token(
        subject="user-123",
        expires_delta=timedelta(seconds=-10),
    )

    with pytest.raises(AppException) as exc_info:
        Security.decode_access_token(token)

    assert exc_info.value.status_code == 401
    assert exc_info.value.code == "UNAUTHORIZED"


def test_invalid_token_raises_unauthorized() -> None:
    """Malformed or tampered JWT raises AppException 401 UNAUTHORIZED."""
    with pytest.raises(AppException) as exc_info:
        Security.decode_access_token("not.a.valid.jwt")

    assert exc_info.value.status_code == 401
    assert exc_info.value.code == "UNAUTHORIZED"
