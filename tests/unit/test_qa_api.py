import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import status
from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.api.v1.messages import get_qa_service
from app.clients.youtube_client import PermanentProcessingError
from app.core.database import get_db_session
from app.core.exceptions import AppException
from app.main import app
from app.models.conversation import Conversation
from app.models.message import Message
from app.models.user import User
from app.models.video import Video, VideoStatus
from app.services.qa_service import QuestionAnsweringService
from app.services.vector_store import RetrievedChunk


class _ScalarList:
    def __init__(self, items):
        self._items = items

    def all(self):
        return self._items


def _make_qa_store():
    """In-memory async session mock for QA endpoint tests."""
    conversations: dict[uuid.UUID, Conversation] = {}
    videos: list[Video] = []
    messages: list[Message] = []
    session = AsyncMock()
    pending_add: list[object] = []

    async def scalar(stmt):
        table_name = stmt.get_final_froms()[0].name
        params = stmt.compile().params
        uuid_vals = [v for v in params.values() if isinstance(v, uuid.UUID)]

        if table_name == "conversations" and len(uuid_vals) >= 2:
            cid, uid = uuid_vals[0], uuid_vals[1]
            conv = conversations.get(cid)
            if conv is not None and conv.user_id == uid:
                return conv
            return None

        if table_name == "videos" and "count" in str(stmt).lower():
            cid = uuid_vals[0]
            return sum(
                1
                for v in videos
                if v.conversation_id == cid and v.status == VideoStatus.READY.value
            )

        return None

    async def scalars(stmt):
        table_name = stmt.get_final_froms()[0].name
        params = stmt.compile().params
        uuid_vals = [v for v in params.values() if isinstance(v, uuid.UUID)]

        if table_name == "messages":
            cid = uuid_vals[0]
            conv_msgs = [m for m in messages if m.conversation_id == cid]
            conv_msgs.sort(key=lambda m: (m.created_at, m.id), reverse=True)
            return _ScalarList(conv_msgs[: stmt._limit] if stmt._limit else conv_msgs)

        return _ScalarList([])

    def add(obj):
        pending_add.append(obj)

    async def commit():
        now = datetime.now(UTC)
        for obj in pending_add:
            if isinstance(obj, Message):
                if obj.id is None:
                    obj.id = uuid.uuid4()
                if obj.created_at is None:
                    obj.created_at = now
                messages.append(obj)
        pending_add.clear()

    async def refresh(_obj):
        return None

    session.scalar = AsyncMock(side_effect=scalar)
    session.scalars = AsyncMock(side_effect=scalars)
    session.add = MagicMock(side_effect=add)
    session.commit = AsyncMock(side_effect=commit)
    session.refresh = AsyncMock(side_effect=refresh)
    return session, conversations, videos, messages


@pytest.fixture
def qa_setup():
    """Provide TestClient with mocked DB, user, embeddings, vector store, and LLM."""
    session, conversations, videos, messages = _make_qa_store()
    old_time = datetime.now(UTC) - timedelta(minutes=15)
    user_a = User(
        id=uuid.uuid4(),
        email="a@example.com",
        password_hash="hash",
        created_at=old_time,
        updated_at=old_time,
    )
    conv_id = uuid.uuid4()
    conversations[conv_id] = Conversation(
        id=conv_id,
        user_id=user_a.id,
        title="Python Concurrency",
        created_at=old_time,
        updated_at=old_time,
    )

    embedding_client = MagicMock()
    embedding_client.embed_text_async = AsyncMock(return_value=[0.1, 0.2, 0.3])

    video_id = uuid.uuid4()
    chunk_id = uuid.uuid4()
    vector_store = MagicMock()
    vector_store.search_similar_chunks = AsyncMock(
        return_value=[
            RetrievedChunk(
                chunk_id=chunk_id,
                video_id=video_id,
                video_title="Python GIL Explained",
                content="The GIL allows one thread to execute Python bytecode at a time.",
                start_time=35.5,
                end_time=92.0,
                distance=0.12,
            )
        ]
    )

    llm_client = MagicMock()
    llm_client.generate_answer = AsyncMock(
        return_value="The GIL ensures only one thread executes Python bytecode at a time [00:35]."
    )

    qa_service = QuestionAnsweringService(
        vector_store=vector_store,
        embedding_client=embedding_client,
        llm_client=llm_client,
    )

    async def override_db():
        yield session

    async def override_user():
        return user_a

    app.dependency_overrides[get_db_session] = override_db
    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[get_qa_service] = lambda: qa_service

    with TestClient(app) as client:
        yield (
            client,
            user_a,
            conv_id,
            video_id,
            chunk_id,
            old_time,
            conversations,
            videos,
            messages,
            embedding_client,
            llm_client,
        )

    app.dependency_overrides.clear()


def test_ask_question_happy_path(qa_setup) -> None:
    """POST /messages returns 201 with user + assistant messages, citations, and updated_at."""
    (
        client,
        _user_a,
        conv_id,
        video_id,
        chunk_id,
        old_time,
        conversations,
        videos,
        messages,
        _emb,
        _llm,
    ) = qa_setup

    videos.append(
        Video(
            id=video_id,
            conversation_id=conv_id,
            youtube_video_id="abc123xyz",
            title="Python GIL Explained",
            status=VideoStatus.READY.value,
        )
    )

    resp = client.post(
        f"/api/v1/conversations/{conv_id}/messages",
        json={"content": "Explain how Python's GIL works."},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["user_message"]["role"] == "USER"
    assert data["user_message"]["content"] == "Explain how Python's GIL works."
    assert data["assistant_message"]["role"] == "ASSISTANT"
    assert "GIL" in data["assistant_message"]["content"]
    assert data["assistant_message"]["citations"] == [
        {
            "video_id": str(video_id),
            "chunk_id": str(chunk_id),
            "start_time": 35.5,
            "end_time": 92.0,
        }
    ]
    assert len(messages) == 2
    assert conversations[conv_id].updated_at > old_time


def test_ask_question_requires_at_least_one_ready_video(qa_setup) -> None:
    """POST /messages returns 409 NO_READY_VIDEOS when no video in conversation is READY."""
    (
        client,
        _user_a,
        conv_id,
        video_id,
        _chunk_id,
        _old_time,
        _conversations,
        videos,
        messages,
        _emb,
        _llm,
    ) = qa_setup

    videos.append(
        Video(
            id=video_id,
            conversation_id=conv_id,
            youtube_video_id="abc123xyz",
            status=VideoStatus.PROCESSING.value,
        )
    )

    resp = client.post(
        f"/api/v1/conversations/{conv_id}/messages",
        json={"content": "Explain the GIL."},
    )
    assert resp.status_code == 409
    assert resp.json()["detail"]["code"] == "NO_READY_VIDEOS"
    assert messages == []


def test_ask_question_blank_content_and_missing_conversation(qa_setup) -> None:
    """Blank content returns 422; unknown conversation returns 404."""
    client, *_rest = qa_setup
    conv_id = _rest[1]

    blank_resp = client.post(
        f"/api/v1/conversations/{conv_id}/messages",
        json={"content": "   "},
    )
    assert blank_resp.status_code == 422

    missing_resp = client.post(
        f"/api/v1/conversations/{uuid.uuid4()}/messages",
        json={"content": "Hello?"},
    )
    assert missing_resp.status_code == 404
    assert missing_resp.json()["detail"]["code"] == "RESOURCE_NOT_FOUND"


def test_ask_question_provider_failure_does_not_save_orphan_user_message(qa_setup) -> None:
    """When embedding or LLM fails with 502, neither USER nor ASSISTANT message is persisted."""
    (
        client,
        _user_a,
        conv_id,
        video_id,
        _chunk_id,
        _old_time,
        _conversations,
        videos,
        messages,
        embedding_client,
        llm_client,
    ) = qa_setup

    videos.append(
        Video(
            id=video_id,
            conversation_id=conv_id,
            youtube_video_id="abc123xyz",
            status=VideoStatus.READY.value,
        )
    )

    llm_client.generate_answer.side_effect = AppException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        code="LLM_PROVIDER_ERROR",
        message="Upstream LLM timeout.",
    )
    llm_fail = client.post(
        f"/api/v1/conversations/{conv_id}/messages",
        json={"content": "Explain the GIL."},
    )
    assert llm_fail.status_code == 502
    assert llm_fail.json()["detail"]["code"] == "LLM_PROVIDER_ERROR"
    assert messages == []

    embedding_client.embed_text_async.side_effect = PermanentProcessingError("Missing key")
    emb_fail = client.post(
        f"/api/v1/conversations/{conv_id}/messages",
        json={"content": "Explain the GIL."},
    )
    assert emb_fail.status_code == 502
    assert emb_fail.json()["detail"]["code"] == "EMBEDDING_PROVIDER_ERROR"
    assert messages == []


async def test_llm_client_omits_temperature_by_default_and_logs_400(monkeypatch, caplog) -> None:
    """LLMClient omits temperature when unset and logs upstream 4xx error body."""
    import logging

    import httpx

    from app.clients.llm_client import LLMClient

    captured_json: dict = {}

    class _FakeAsyncClient:
        def __init__(self, **_kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, _url, **_kwargs):
            captured_json.update(_kwargs["json"])
            return httpx.Response(400, text='{"error":"unsupported parameter: temperature"}')

    monkeypatch.setattr("app.clients.llm_client.httpx.AsyncClient", _FakeAsyncClient)
    client = LLMClient(api_key="test-key", model="gpt-6-luna", temperature=None)

    with caplog.at_level(logging.ERROR, logger="app.clients.llm_client"):
        with pytest.raises(AppException) as exc_info:
            await client.generate_answer([{"role": "user", "content": "hi"}])

    assert exc_info.value.status_code == 502
    assert "temperature" not in captured_json
    assert any("unsupported parameter" in rec.getMessage() for rec in caplog.records)


def test_ask_question_unrelated_returns_clean_message_without_citations(qa_setup) -> None:
    """When chunks exceed max_distance or LLM returns [NO_ANSWER], citations are omitted."""
    (
        client,
        _user_a,
        conv_id,
        video_id,
        chunk_id,
        _old_time,
        _conversations,
        videos,
        _messages,
        _emb,
        llm_client,
    ) = qa_setup

    videos.append(
        Video(
            id=video_id,
            conversation_id=conv_id,
            youtube_video_id="abc123xyz",
            title="Zip Compression",
            status=VideoStatus.READY.value,
        )
    )

    # Case 1: retrieved chunk is too distant (unrelated) -> skip LLM & return no citations
    qa_override = app.dependency_overrides[get_qa_service]()
    qa_override._vector_store.search_similar_chunks = AsyncMock(
        return_value=[
            RetrievedChunk(
                chunk_id=chunk_id,
                video_id=video_id,
                video_title="Zip Compression",
                content="Huffman coding compresses files.",
                start_time=10.0,
                end_time=20.0,
                distance=0.85,
            )
        ]
    )
    resp1 = client.post(
        f"/api/v1/conversations/{conv_id}/messages",
        json={"content": "How does Uber architecture work?"},
    )
    assert resp1.status_code == 201
    assert resp1.json()["assistant_message"]["citations"] is None
    assert "don't cover" in resp1.json()["assistant_message"]["content"].lower()
    llm_client.generate_answer.assert_not_called()

    # Case 2: chunk passes threshold, but LLM marks [NO_ANSWER] -> strip marker & omit citations
    qa_override._vector_store.search_similar_chunks = AsyncMock(
        return_value=[
            RetrievedChunk(
                chunk_id=chunk_id,
                video_id=video_id,
                video_title="Zip Compression",
                content="Huffman coding compresses files.",
                start_time=10.0,
                end_time=20.0,
                distance=0.40,
            )
        ]
    )
    llm_client.generate_answer = AsyncMock(
        return_value="[NO_ANSWER] That topic isn't covered in this video."
    )
    resp2 = client.post(
        f"/api/v1/conversations/{conv_id}/messages",
        json={"content": "Does it cover Kafka?"},
    )
    assert resp2.status_code == 201
    assert resp2.json()["assistant_message"]["content"] == "That topic isn't covered in this video."
    assert resp2.json()["assistant_message"]["citations"] is None
