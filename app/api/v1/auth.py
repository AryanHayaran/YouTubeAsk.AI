from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.schemas.auth import (
    LoginRequest,
    LoginResponse,
    LoginUserSummary,
    SignupRequest,
    SignupResponse,
)
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


def get_auth_service() -> AuthService:
    """Provide AuthService instance."""
    return AuthService()


@router.post(
    "/signup",
    response_model=SignupResponse,
    status_code=status.HTTP_201_CREATED,
)
async def signup(
    payload: SignupRequest,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> SignupResponse:
    """Register a new user account."""
    user = await auth_service.signup(
        session=session,
        email=payload.email,
        password=payload.password,
    )
    return SignupResponse.model_validate(user)


@router.post(
    "/login",
    response_model=LoginResponse,
    status_code=status.HTTP_200_OK,
)
async def login(
    payload: LoginRequest,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> LoginResponse:
    """Authenticate user credentials and issue a JWT access token."""
    access_token, user = await auth_service.login(
        session=session,
        email=payload.email,
        password=payload.password,
    )
    return LoginResponse(
        access_token=access_token,
        token_type="bearer",
        user=LoginUserSummary.model_validate(user),
    )
