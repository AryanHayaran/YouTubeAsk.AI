import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import select, text

from app.clients.youtube_client import TranscriptSegment
from app.core.config import get_settings
from app.core.database import DatabaseManager
from app.models import Conversation, Message, TranscriptChunk, User, Video, VideoStatus
from app.services.auth_service import AuthService
from app.services.conversation_service import ConversationService
from app.services.message_service import MessageService
from app.services.qa_service import QuestionAnsweringService
from app.services.vector_store import VectorStore
from app.services.video_processing_service import VideoProcessingService


def _make_unit_vector(dim: int, hot_index: int) -> list[float]:
    vec = [0.0] * dim
    vec[hot_index] = 1.0
    return vec


@pytest.fixture
async def db_manager():
    """Provide a DatabaseManager connected to local PostgreSQL, or skip if unreachable."""
    settings = get_settings()
    manager = DatabaseManager(
        async_url=settings.async_database_url,
        sync_url=settings.sync_database_url,
    )
    try:
        async with manager.create_async_session() as session:
            await session.execute(text("SELECT 1"))
    except Exception as exc:
        await manager.dispose_async()
        manager.dispose_sync()
        pytest.skip(f"PostgreSQL not reachable for integration tests: {exc}")

    try:
        yield manager
    finally:
        await manager.dispose_async()
        manager.dispose_sync()


async def test_postgres_end_to_end_rag_and_cascade_flow(db_manager: DatabaseManager) -> None:
    """Verify auth, conversations, atomic claim, pgvector search, QA, pagination, and cascade."""
    dim = get_settings().EMBEDDING_DIMENSION
    email = f"int-{uuid.uuid4()}@example.com"
    auth_service = AuthService()
    conv_service = ConversationService()
    msg_service = MessageService(conversation_service=conv_service)
    vector_store = VectorStore()

    async with db_manager.create_async_session() as session:
        user = await auth_service.signup(session, email=email, password="StrongPassword123")
        user_id = user.id

    try:
        async with db_manager.create_async_session() as session:
            token, logged_in_user = await auth_service.login(
                session, email=email, password="StrongPassword123"
            )
            assert token
            assert logged_in_user.id == user_id

            conv = await conv_service.create_conversation(
                session, user_id=user_id, title="Integration RAG"
            )
            conv_id = conv.id

            video_ready = Video(
                conversation_id=conv_id,
                youtube_video_id="ready_vid_01",
                status=VideoStatus.QUEUED.value,
            )
            video_processing = Video(
                conversation_id=conv_id,
                youtube_video_id="proc_vid_02",
                status=VideoStatus.PROCESSING.value,
            )
            session.add(video_ready)
            session.add(video_processing)
            await session.commit()
            await session.refresh(video_ready)
            ready_video_id = video_ready.id

        # Sync session: atomic claim + VectorStore + VideoProcessingService
        vec_gil = _make_unit_vector(dim, 0)
        vec_other = _make_unit_vector(dim, 1)

        yt_client = MagicMock()
        yt_client.fetch_metadata.return_value = ("Python GIL", "Core Python")
        yt_client.fetch_transcript.return_value = [
            TranscriptSegment(
                text="The GIL serializes bytecode execution.",
                start=10.0,
                duration=5.0,
            ),
            TranscriptSegment(text="Asyncio uses an event loop.", start=20.0, duration=5.0),
        ]

        emb_client = MagicMock()
        emb_client.embed_texts_sync.return_value = [vec_gil, vec_other]

        vp_service = VideoProcessingService(
            youtube_client=yt_client,
            embedding_client=emb_client,
            vector_store=vector_store,
            max_chunk_chars=45,
        )

        with db_manager.create_sync_session() as sync_session:
            assert vp_service.process_video(sync_session, ready_video_id) is True
            # Second claim on READY video must be skipped atomically
            assert vp_service.process_video(sync_session, ready_video_id) is False

        # Async session: pgvector similarity search + QA + cursor pagination
        async_emb_client = MagicMock()
        async_emb_client.embed_text_async = AsyncMock(return_value=vec_gil)
        llm_client = MagicMock()
        llm_client.generate_answer = AsyncMock(return_value="The GIL serializes Python bytecode.")

        qa_service = QuestionAnsweringService(
            conversation_service=conv_service,
            vector_store=vector_store,
            embedding_client=async_emb_client,
            llm_client=llm_client,
        )

        async with db_manager.create_async_session() as session:
            u1, a1 = await qa_service.ask_question(
                session, user_id=user_id, conversation_id=conv_id, content="What is the GIL?"
            )
            assert u1.role == "USER"
            assert a1.role == "ASSISTANT"
            assert a1.citations is not None
            assert a1.citations[0]["video_id"] == str(ready_video_id)
            assert a1.citations[0]["start_time"] == 10.0

            u2, a2 = await qa_service.ask_question(
                session, user_id=user_id, conversation_id=conv_id, content="Follow up?"
            )
            assert u2.id != u1.id and a2.id != a1.id

            page1, next_cursor, has_more = await msg_service.get_message_history(
                session, user_id=user_id, conversation_id=conv_id, limit=2
            )
            assert [m.id for m in page1] == [u2.id, a2.id]
            assert has_more is True
            assert next_cursor is not None

            page2, next_cursor_2, has_more_2 = await msg_service.get_message_history(
                session, user_id=user_id, conversation_id=conv_id, limit=2, before=next_cursor
            )
            assert [m.id for m in page2] == [u1.id, a1.id]
            assert has_more_2 is False
            assert next_cursor_2 is None

            # Delete conversation and verify ON DELETE CASCADE removed videos, chunks, messages
            await conv_service.delete_conversation(
                session, user_id=user_id, conversation_id=conv_id
            )
            assert (
                await session.scalar(select(Conversation).where(Conversation.id == conv_id))
                is None
            )
            assert (
                await session.scalar(select(Video).where(Video.conversation_id == conv_id))
                is None
            )
            assert (
                await session.scalar(select(Message).where(Message.conversation_id == conv_id))
                is None
            )
            assert (
                await session.scalar(
                    select(TranscriptChunk).where(TranscriptChunk.video_id == ready_video_id)
                )
                is None
            )
    finally:
        async with db_manager.create_async_session() as session:
            user_row = await session.scalar(select(User).where(User.id == user_id))
            if user_row is not None:
                await session.delete(user_row)
                await session.commit()
