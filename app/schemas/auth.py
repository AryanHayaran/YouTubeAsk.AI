import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class SignupRequest(BaseModel):
    """Request body for user registration."""

    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class SignupResponse(BaseModel):
    """Response body for user registration."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    created_at: datetime


class LoginRequest(BaseModel):
    """Request body for user login."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class LoginUserSummary(BaseModel):
    """Public user summary returned in login response."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr


class LoginResponse(BaseModel):
    """Response body for successful login."""

    access_token: str
    token_type: str = "bearer"
    user: LoginUserSummary
