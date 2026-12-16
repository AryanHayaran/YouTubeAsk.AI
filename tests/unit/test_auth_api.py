import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.core.database import get_db_session
from app.core.exceptions import AppException
from app.core.security import Security
from app.main import app
from app.models.user import User


def _make_fake_session() -> tuple[AsyncMock, dict[str, User]]:
    """Create an async session mock backed by an in-memory user store."""
    users_by_email: dict[str, User] = {}
    session = AsyncMock()
    added: list[User] = []

    async def scalar(stmt):
        # Inspect compiled SQL parameters to support lookup by email or id
        params = stmt.compile().params
        for value in params.values():
            if isinstance(value, str) and value in users_by_email:
                return users_by_email[value]
            if isinstance(value, uuid.UUID):
                for user in users_by_email.values():
                    if user.id == value:
                        return user
        return None

    def add(obj: User) -> None:
        added.append(obj)

    async def commit() -> None:
        now = datetime.now(UTC)
        for obj in added:
            if obj.id is None:
                obj.id = uuid.uuid4()
            if obj.created_at is None:
                obj.created_at = now
            if obj.updated_at is None:
                obj.updated_at = now
            users_by_email[obj.email] = obj
        added.clear()

    async def refresh(_obj: User) -> None:
        return None

    session.scalar = AsyncMock(side_effect=scalar)
    session.add = MagicMock(side_effect=add)
    session.commit = AsyncMock(side_effect=commit)
    session.refresh = AsyncMock(side_effect=refresh)
    session.rollback = AsyncMock()
    return session, users_by_email


@pytest.fixture
def auth_client():
    """Provide TestClient with an overridden in-memory AsyncSession."""
    session, users_by_email = _make_fake_session()

    async def override_db():
        yield session

    app.dependency_overrides[get_db_session] = override_db
    with TestClient(app) as client:
        yield client, session, users_by_email
    app.dependency_overrides.clear()


def test_signup_and_login_flow(auth_client) -> None:
    """User can sign up, receives 201, and can log in to receive a JWT."""
    client, _session, users_by_email = auth_client

    signup_resp = client.post(
        "/api/v1/auth/signup",
        json={"email": "User@Example.com", "password": "StrongPassword123"},
    )
    assert signup_resp.status_code == 201
    signup_data = signup_resp.json()
    assert signup_data["email"] == "user@example.com"
    assert "id" in signup_data
    assert "created_at" in signup_data
    assert "password" not in signup_data
    assert "password_hash" not in signup_data

    # Stored password must be hashed
    stored_user = users_by_email["user@example.com"]
    assert stored_user.password_hash != "StrongPassword123"

    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "user@example.com", "password": "StrongPassword123"},
    )
    assert login_resp.status_code == 200
    login_data = login_resp.json()
    assert login_data["token_type"] == "bearer"
    assert login_data["user"] == {
        "id": signup_data["id"],
        "email": "user@example.com",
    }
    decoded = Security.decode_access_token(login_data["access_token"])
    assert decoded["sub"] == signup_data["id"]


def test_signup_duplicate_email_returns_409(auth_client) -> None:
    """Duplicate email registration returns 409 EMAIL_ALREADY_EXISTS."""
    client, _session, _users = auth_client

    first = client.post(
        "/api/v1/auth/signup",
        json={"email": "dup@example.com", "password": "StrongPassword123"},
    )
    assert first.status_code == 201

    second = client.post(
        "/api/v1/auth/signup",
        json={"email": "DUP@example.com", "password": "StrongPassword123"},
    )
    assert second.status_code == 409
    assert second.json()["detail"]["code"] == "EMAIL_ALREADY_EXISTS"


def test_signup_short_password_returns_422(auth_client) -> None:
    """Password shorter than 8 characters fails request validation."""
    client, _session, _users = auth_client

    resp = client.post(
        "/api/v1/auth/signup",
        json={"email": "short@example.com", "password": "123"},
    )
    assert resp.status_code == 422


def test_login_invalid_credentials_returns_401(auth_client) -> None:
    """Wrong password or unknown email returns 401 INVALID_CREDENTIALS."""
    client, _session, _users = auth_client

    client.post(
        "/api/v1/auth/signup",
        json={"email": "valid@example.com", "password": "StrongPassword123"},
    )

    wrong_pw = client.post(
        "/api/v1/auth/login",
        json={"email": "valid@example.com", "password": "WrongPassword"},
    )
    assert wrong_pw.status_code == 401
    assert wrong_pw.json()["detail"]["code"] == "INVALID_CREDENTIALS"

    unknown_email = client.post(
        "/api/v1/auth/login",
        json={"email": "missing@example.com", "password": "StrongPassword123"},
    )
    assert unknown_email.status_code == 401
    assert unknown_email.json()["detail"]["code"] == "INVALID_CREDENTIALS"


async def test_get_current_user_dependency() -> None:
    """get_current_user resolves a valid Bearer JWT and rejects missing/invalid ones."""
    session, users_by_email = _make_fake_session()
    user_id = uuid.uuid4()
    user = User(
        id=user_id,
        email="me@example.com",
        password_hash="hashed",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    users_by_email[user.email] = user

    token = Security.create_access_token(subject=str(user_id))
    resolved = await get_current_user(
        credentials=HTTPAuthorizationCredentials(scheme="Bearer", credentials=token),
        session=session,
    )
    assert resolved.id == user_id

    with pytest.raises(AppException) as missing_exc:
        await get_current_user(credentials=None, session=session)
    assert missing_exc.value.status_code == 401

    with pytest.raises(AppException) as bad_exc:
        await get_current_user(
            credentials=HTTPAuthorizationCredentials(scheme="Bearer", credentials="bad-token"),
            session=session,
        )
    assert bad_exc.value.status_code == 401
