from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from fastapi import status
from pwdlib import PasswordHash

from app.core.config import get_settings
from app.core.exceptions import AppException


class Security:
    """Password hashing, password verification, and JWT token utilities."""

    _password_hash = PasswordHash.recommended()

    @classmethod
    def hash_password(cls, password: str) -> str:
        """Hash a plain-text password using Argon2."""
        return cls._password_hash.hash(password)

    @classmethod
    def verify_password(cls, plain_password: str, hashed_password: str) -> bool:
        """Verify a plain-text password against its stored hash."""
        return cls._password_hash.verify(plain_password, hashed_password)

    @staticmethod
    def create_access_token(
        subject: str,
        expires_delta: timedelta | None = None,
    ) -> str:
        """Create a signed JWT access token for the given subject (user ID)."""
        settings = get_settings()
        expire = datetime.now(UTC) + (
            expires_delta or timedelta(minutes=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES)
        )
        payload: dict[str, Any] = {
            "sub": subject,
            "exp": expire,
            "iat": datetime.now(UTC),
        }
        return jwt.encode(
            payload,
            settings.JWT_SECRET_KEY,
            algorithm=settings.JWT_ALGORITHM,
        )

    @staticmethod
    def decode_access_token(token: str) -> dict[str, Any]:
        """Decode and validate a JWT access token."""
        settings = get_settings()
        try:
            payload = jwt.decode(
                token,
                settings.JWT_SECRET_KEY,
                algorithms=[settings.JWT_ALGORITHM],
            )
        except jwt.PyJWTError as exc:
            raise AppException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                code="UNAUTHORIZED",
                message="Invalid or expired authentication token.",
            ) from exc

        if not payload.get("sub"):
            raise AppException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                code="UNAUTHORIZED",
                message="Invalid authentication token payload.",
            )
        return payload
