import logging

from fastapi import status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException
from app.core.security import Security
from app.models.user import User

logger = logging.getLogger(__name__)


class AuthService:
    """Handles user signup and login business logic."""

    @staticmethod
    def _normalize_email(email: str) -> str:
        return email.strip().lower()

    async def signup(self, session: AsyncSession, email: str, password: str) -> User:
        """Register a new user with a unique email and hashed password."""
        normalized_email = self._normalize_email(email)

        existing = await session.scalar(select(User).where(User.email == normalized_email))
        if existing is not None:
            logger.warning("Signup rejected: email already exists (%s)", normalized_email)
            raise AppException(
                status_code=status.HTTP_409_CONFLICT,
                code="EMAIL_ALREADY_EXISTS",
                message="An account with this email already exists.",
            )

        user = User(
            email=normalized_email,
            password_hash=Security.hash_password(password),
        )
        session.add(user)
        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            raise AppException(
                status_code=status.HTTP_409_CONFLICT,
                code="EMAIL_ALREADY_EXISTS",
                message="An account with this email already exists.",
            ) from exc

        await session.refresh(user)
        logger.info("User signed up: user_id=%s", user.id)
        return user

    async def login(self, session: AsyncSession, email: str, password: str) -> tuple[str, User]:
        """Authenticate a user and return (access_token, user)."""
        normalized_email = self._normalize_email(email)
        user = await session.scalar(select(User).where(User.email == normalized_email))

        if user is None or not Security.verify_password(password, user.password_hash):
            logger.warning("Failed login attempt for email=%s", normalized_email)
            raise AppException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                code="INVALID_CREDENTIALS",
                message="Invalid email or password.",
            )

        access_token = Security.create_access_token(subject=str(user.id))
        logger.info("User logged in: user_id=%s", user.id)
        return access_token, user
