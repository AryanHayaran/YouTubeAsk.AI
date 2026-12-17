import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.core.database import get_db_session
from app.main import app
from app.models.conversation import Conversation
from app.models.message import Message
from app.models.user import User
from app.models.video import Video
from app.services.message_service import MessageService


class _ScalarResult:
    def __init__(self, items):
        self._items = items

    def all(self):
        return self._items


def _make_store():
    """In-memory store simulating conversations, videos, and messages."""
    conversations: dict[uuid.UUID, Conversation] = {}
    messages: list[Message] = []
    session = AsyncMock()
    pending_add: list[object] = []

    async def scalar(stmt):
        table_name = stmt.froms[0].name
        params = stmt.compile().params

        if table_name == "conversations":
            conv_id = next((v for v in params.values() if isinstance(v, uuid.UUID)), None)
            # Extract all UUID params (id, user_id)
            uuid_vals = [v for v in params.values() if isinstance(v, uuid.UUID)]
            if len(uuid_vals) >= 2:
                cid, uid = uuid_vals[0], uuid_vals[1]
                conv = conversations.get(cid)
                if conv is not None and conv.user_id == uid:
                    return conv
            elif conv_id is not None:
                return conversations.get(conv_id)
        return None

    async def scalars(stmt):
        table_name = stmt.froms[0].name
        params = stmt.compile().params
        uuid_vals = [v for v in params.values() if isinstance(v, uuid.UUID)]

        if table_name == "conversations":
            user_id = uuid_vals[0]
            user_convs = [c for c in conversations.values() if c.user_id == user_id]
            user_convs.sort(key=lambda c: (c.updated_at, c.created_at), reverse=True)
            return _ScalarResult(user_convs)

        if table_name == "messages":
            conv_id = uuid_vals[0]
            conv_msgs = [m for m in messages if m.conversation_id == conv_id]

            # Apply cursor filter if tuple_(created_at, id) < (cursor_dt, cursor_id) is present
            dt_vals = [v for v in params.values() if isinstance(v, datetime)]
            if dt_vals and len(uuid_vals) >= 2:
                cursor_dt = dt_vals[0]
                cursor_id = uuid_vals[1]
                conv_msgs = [m for m in conv_msgs if (m.created_at, m.id) < (cursor_dt, cursor_id)]

            conv_msgs.sort(key=lambda m: (m.created_at, m.id), reverse=True)
            limit = stmt._limit
            if limit is not None:
                conv_msgs = conv_msgs[:limit]
            return _ScalarResult(conv_msgs)

        return _ScalarResult([])

    def add(obj):
        pending_add.append(obj)

    async def commit():
        now = datetime.now(UTC)
        for obj in pending_add:
            if isinstance(obj, Conversation):
                if obj.id is None:
                    obj.id = uuid.uuid4()
                if obj.created_at is None:
                    obj.created_at = now
                if obj.updated_at is None:
                    obj.updated_at = now
                if obj.videos is None:
                    obj.videos = []
                conversations[obj.id] = obj
        pending_add.clear()

    async def refresh(_obj):
        return None

    async def delete(obj):
        if isinstance(obj, Conversation):
            conversations.pop(obj.id, None)
            messages[:] = [m for m in messages if m.conversation_id != obj.id]

    session.scalar = AsyncMock(side_effect=scalar)
    session.scalars = AsyncMock(side_effect=scalars)
    session.add = MagicMock(side_effect=add)
    session.commit = AsyncMock(side_effect=commit)
    session.refresh = AsyncMock(side_effect=refresh)
    session.delete = AsyncMock(side_effect=delete)
    return session, conversations, messages


@pytest.fixture
def client_with_user():
    """Provide TestClient authenticated as user_a alongside an in-memory DB store."""
    session, conversations, messages = _make_store()
    now = datetime.now(UTC)
    user_a = User(
        id=uuid.uuid4(),
        email="a@example.com",
        password_hash="hash",
        created_at=now,
        updated_at=now,
    )
    user_b = User(
        id=uuid.uuid4(),
        email="b@example.com",
        password_hash="hash",
        created_at=now,
        updated_at=now,
    )

    async def override_db():
        yield session

    async def override_user():
        return user_a

    app.dependency_overrides[get_db_session] = override_db
    app.dependency_overrides[get_current_user] = override_user
    with TestClient(app) as client:
        yield client, user_a, user_b, conversations, messages
    app.dependency_overrides.clear()


def test_conversations_require_authentication() -> None:
    """Protected conversation endpoints return 401 without Bearer token."""
    with TestClient(app) as client:
        resp = client.get("/api/v1/conversations")
    assert resp.status_code == 401
    assert resp.json()["detail"]["code"] == "UNAUTHORIZED"


def test_create_and_list_conversations(client_with_user) -> None:
    """User can create conversations (with or without title) and list them newest-updated first."""
    client, user_a, user_b, conversations, _messages = client_with_user

    r1 = client.post("/api/v1/conversations", json={"title": "Python GIL"})
    assert r1.status_code == 201
    c1 = r1.json()
    assert c1["title"] == "Python GIL"

    r2 = client.post("/api/v1/conversations", json={})
    assert r2.status_code == 201
    c2 = r2.json()
    assert c2["title"] is None

    # Make c2 newer than c1 and add another user's conversation that must stay hidden
    conversations[uuid.UUID(c2["id"])].updated_at = datetime.now(UTC) + timedelta(minutes=5)
    other_id = uuid.uuid4()
    conversations[other_id] = Conversation(
        id=other_id,
        user_id=user_b.id,
        title="Other User",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
        videos=[],
    )

    list_resp = client.get("/api/v1/conversations")
    assert list_resp.status_code == 200
    items = list_resp.json()["conversations"]
    assert [item["id"] for item in items] == [c2["id"], c1["id"]]


def test_get_and_delete_conversation_with_ownership(client_with_user) -> None:
    """Get returns attached videos; other user's or missing conversations return 404."""
    client, user_a, user_b, conversations, _messages = client_with_user

    now = datetime.now(UTC)
    conv_id = uuid.uuid4()
    conversations[conv_id] = Conversation(
        id=conv_id,
        user_id=user_a.id,
        title="System Design",
        created_at=now,
        updated_at=now,
        videos=[
            Video(
                id=uuid.uuid4(),
                conversation_id=conv_id,
                youtube_video_id="abc123xyz",
                title="Video 1",
                channel_name="Tech",
                status="READY",
                error_message=None,
                created_at=now,
                updated_at=now,
            )
        ],
    )

    other_conv_id = uuid.uuid4()
    conversations[other_conv_id] = Conversation(
        id=other_conv_id,
        user_id=user_b.id,
        title="Private",
        created_at=now,
        updated_at=now,
        videos=[],
    )

    detail = client.get(f"/api/v1/conversations/{conv_id}")
    assert detail.status_code == 200
    body = detail.json()
    assert body["id"] == str(conv_id)
    assert len(body["videos"]) == 1
    assert body["videos"][0]["status"] == "READY"

    # Accessing another user's conversation returns 404
    forbidden_get = client.get(f"/api/v1/conversations/{other_conv_id}")
    assert forbidden_get.status_code == 404
    assert forbidden_get.json()["detail"]["code"] == "RESOURCE_NOT_FOUND"

    # Deleting another user's conversation returns 404
    forbidden_del = client.delete(f"/api/v1/conversations/{other_conv_id}")
    assert forbidden_del.status_code == 404

    # Deleting own conversation returns 204 and removes it
    ok_del = client.delete(f"/api/v1/conversations/{conv_id}")
    assert ok_del.status_code == 204
    assert client.get(f"/api/v1/conversations/{conv_id}").status_code == 404


def test_message_history_cursor_pagination(client_with_user) -> None:
    """Message history returns chronological pages and paginates older messages via before."""
    client, user_a, _user_b, conversations, messages = client_with_user

    base_time = datetime(2026, 12, 16, 10, 0, 0, tzinfo=UTC)
    conv_id = uuid.uuid4()
    conversations[conv_id] = Conversation(
        id=conv_id,
        user_id=user_a.id,
        title="History Test",
        created_at=base_time,
        updated_at=base_time,
        videos=[],
    )

    # Create 5 messages m0..m4 in chronological order
    created_ids: list[str] = []
    for i in range(5):
        msg_id = uuid.uuid4()
        created_ids.append(str(msg_id))
        messages.append(
            Message(
                id=msg_id,
                conversation_id=conv_id,
                role="USER" if i % 2 == 0 else "ASSISTANT",
                content=f"msg-{i}",
                citations=None,
                created_at=base_time + timedelta(seconds=i),
            )
        )

    # Page 1: limit=2 -> should return [msg-3, msg-4] (most recent 2 in chronological order)
    page1 = client.get(f"/api/v1/conversations/{conv_id}/messages?limit=2")
    assert page1.status_code == 200
    p1 = page1.json()
    assert [m["content"] for m in p1["messages"]] == ["msg-3", "msg-4"]
    assert p1["pagination"]["has_more"] is True
    assert p1["pagination"]["next_cursor"] is not None

    # Page 2: before=next_cursor -> should return [msg-1, msg-2]
    cursor1 = p1["pagination"]["next_cursor"]
    page2 = client.get(f"/api/v1/conversations/{conv_id}/messages?limit=2&before={cursor1}")
    assert page2.status_code == 200
    p2 = page2.json()
    assert [m["content"] for m in p2["messages"]] == ["msg-1", "msg-2"]
    assert p2["pagination"]["has_more"] is True

    # Page 3: before=next_cursor -> should return [msg-0], has_more=False, next_cursor=None
    cursor2 = p2["pagination"]["next_cursor"]
    page3 = client.get(f"/api/v1/conversations/{conv_id}/messages?limit=2&before={cursor2}")
    assert page3.status_code == 200
    p3 = page3.json()
    assert [m["content"] for m in p3["messages"]] == ["msg-0"]
    assert p3["pagination"]["has_more"] is False
    assert p3["pagination"]["next_cursor"] is None


def test_message_history_invalid_cursor_and_limits(client_with_user) -> None:
    """Invalid cursor returns 400 INVALID_CURSOR; out-of-range limit returns 422."""
    client, user_a, _user_b, conversations, _messages = client_with_user

    conv_id = uuid.uuid4()
    conversations[conv_id] = Conversation(
        id=conv_id,
        user_id=user_a.id,
        title="Validation",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
        videos=[],
    )

    bad_cursor = client.get(f"/api/v1/conversations/{conv_id}/messages?before=not-valid-base64")
    assert bad_cursor.status_code == 400
    assert bad_cursor.json()["detail"]["code"] == "INVALID_CURSOR"

    too_large = client.get(f"/api/v1/conversations/{conv_id}/messages?limit=101")
    assert too_large.status_code == 422

    too_small = client.get(f"/api/v1/conversations/{conv_id}/messages?limit=0")
    assert too_small.status_code == 422


def test_cursor_round_trip() -> None:
    """MessageService encodes and decodes cursor timestamps and UUIDs losslessly."""
    now = datetime.now(UTC)
    msg_id = uuid.uuid4()
    encoded = MessageService.encode_cursor(now, msg_id)
    decoded_dt, decoded_id = MessageService.decode_cursor(encoded)
    assert decoded_dt == now
    assert decoded_id == msg_id
