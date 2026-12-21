import logging
import time
import uuid
from datetime import UTC, datetime, timedelta

import httpx
from fastapi import status
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.embedding_client import EmbeddingClient
from app.clients.llm_client import LLMClient
from app.clients.youtube_client import PermanentProcessingError
from app.core.config import get_settings
from app.core.exceptions import AppException
from app.models.message import Message, MessageRole
from app.models.video import Video, VideoStatus
from app.services.conversation_service import ConversationService
from app.services.vector_store import RetrievedChunk, VectorStore

logger = logging.getLogger(__name__)

_NO_ANSWER_MARKER = "[NO_ANSWER]"
_NO_RELEVANT_INFO_MESSAGE = "The videos in this conversation don't cover that topic."

_SYSTEM_PROMPT = (
    "You are YouTubeAsk.AI, a helpful assistant that answers questions using only the "
    "video content provided below. Ground every claim in the video content and reference "
    "timestamps when helpful. Only if NONE of the user's question can be answered from the "
    f"video content, start your reply with {_NO_ANSWER_MARKER} followed by one short, natural "
    "sentence like 'The video doesn't explain <topic>.' — do not mention 'transcript excerpts' "
    "or internal context. If only part of the question is covered, answer the covered part "
    "and briefly note what isn't covered without using the marker."
)


class QuestionAnsweringService:
    """Orchestrates RAG retrieval, LLM answer generation, and message persistence."""

    def __init__(
        self,
        conversation_service: ConversationService | None = None,
        vector_store: VectorStore | None = None,
        embedding_client: EmbeddingClient | None = None,
        llm_client: LLMClient | None = None,
        history_limit: int = 6,
        top_k: int = 8,
        max_distance: float | None = None,
    ) -> None:
        self._conversation_service = conversation_service or ConversationService()
        self._vector_store = vector_store or VectorStore()
        self._embedding_client = embedding_client or EmbeddingClient()
        self._llm_client = llm_client or LLMClient()
        self._history_limit = history_limit
        self._top_k = top_k
        self._max_distance = (
            max_distance if max_distance is not None else get_settings().RAG_MAX_COSINE_DISTANCE
        )

    @staticmethod
    def _format_timestamp(seconds: float) -> str:
        total_seconds = max(0, int(seconds))
        hours, remainder = divmod(total_seconds, 3600)
        minutes, secs = divmod(remainder, 60)
        if hours > 0:
            return f"{hours:02d}:{minutes:02d}:{secs:02d}"
        return f"{minutes:02d}:{secs:02d}"

    def _build_prompt_messages(
        self,
        question: str,
        history: list[Message],
        chunks: list[RetrievedChunk],
    ) -> list[dict[str, str]]:
        messages: list[dict[str, str]] = [{"role": "system", "content": _SYSTEM_PROMPT}]

        for msg in history:
            role = "user" if msg.role == MessageRole.USER.value else "assistant"
            messages.append({"role": role, "content": msg.content})

        if chunks:
            context_lines = []
            for idx, chunk in enumerate(chunks, start=1):
                title = chunk.video_title or "Untitled Video"
                start_ts = self._format_timestamp(chunk.start_time)
                end_ts = self._format_timestamp(chunk.end_time)
                context_lines.append(
                    f"[{idx}] Video: {title} ({start_ts} - {end_ts})\n{chunk.content}"
                )
            context_block = "\n\n".join(context_lines)
        else:
            context_block = "No relevant transcript excerpts were found."

        user_prompt = (
            f"Retrieved Transcript Excerpts:\n{context_block}\n\n"
            f"Question: {question}"
        )
        messages.append({"role": "user", "content": user_prompt})
        return messages

    async def ask_question(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        content: str,
    ) -> tuple[Message, Message]:
        """Answer a user question over READY videos and save both messages together."""
        start = time.perf_counter()
        conversation = await self._conversation_service.get_conversation(
            session=session,
            user_id=user_id,
            conversation_id=conversation_id,
        )

        ready_count = await session.scalar(
            select(func.count())
            .select_from(Video)
            .where(
                Video.conversation_id == conversation_id,
                Video.status == VideoStatus.READY.value,
            )
        )
        if not ready_count:
            logger.warning("QA rejected: no READY videos (conversation_id=%s)", conversation_id)
            raise AppException(
                status_code=status.HTTP_409_CONFLICT,
                code="NO_READY_VIDEOS",
                message="At least one video must be READY before asking questions.",
            )

        history_stmt = (
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(desc(Message.created_at), desc(Message.id))
            .limit(self._history_limit)
        )
        recent_history = list((await session.scalars(history_stmt)).all())
        recent_history.reverse()

        try:
            query_embedding = await self._embedding_client.embed_text_async(content)
        except (PermanentProcessingError, httpx.HTTPError, ValueError) as exc:
            raise AppException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="EMBEDDING_PROVIDER_ERROR",
                message=f"Failed to generate query embedding: {exc}",
            ) from exc

        chunks = await self._vector_store.search_similar_chunks(
            session=session,
            conversation_id=conversation_id,
            query_embedding=query_embedding,
            top_k=self._top_k,
            max_distance=self._max_distance,
        )
        chunks = [c for c in chunks if c.distance <= self._max_distance]
        logger.info(
            "RAG retrieved %d chunks (conversation_id=%s, distances=%s)",
            len(chunks),
            conversation_id,
            [round(c.distance, 3) for c in chunks],
        )

        if not chunks:
            answer_text = _NO_RELEVANT_INFO_MESSAGE
            citations: list[dict[str, object]] = []
        else:
            prompt_messages = self._build_prompt_messages(
                question=content,
                history=recent_history,
                chunks=chunks,
            )
            answer_text = await self._llm_client.generate_answer(prompt_messages)
            is_full_refusal = False
            if answer_text.startswith(_NO_ANSWER_MARKER):
                answer_text = (
                    answer_text[len(_NO_ANSWER_MARKER) :].strip() or _NO_RELEVANT_INFO_MESSAGE
                )
                is_full_refusal = "\n\n" not in answer_text

            citations = (
                []
                if is_full_refusal
                else [
                    {
                        "video_id": str(chunk.video_id),
                        "chunk_id": str(chunk.chunk_id),
                        "start_time": chunk.start_time,
                        "end_time": chunk.end_time,
                    }
                    for chunk in chunks
                ]
            )

        now = datetime.now(UTC)
        user_message = Message(
            conversation_id=conversation_id,
            role=MessageRole.USER.value,
            content=content,
            citations=None,
            created_at=now,
        )
        assistant_message = Message(
            conversation_id=conversation_id,
            role=MessageRole.ASSISTANT.value,
            content=answer_text,
            citations=citations or None,
            created_at=now + timedelta(microseconds=1),
        )
        conversation.updated_at = now

        session.add(user_message)
        session.add(assistant_message)
        await session.commit()
        await session.refresh(user_message)
        await session.refresh(assistant_message)
        duration_ms = round((time.perf_counter() - start) * 1000, 1)
        logger.info(
            "QA answered (conversation_id=%s, chunks=%d, citations=%d, %.1fms, preview=%r)",
            conversation_id,
            len(chunks),
            len(citations),
            duration_ms,
            answer_text[:200],
        )

        return user_message, assistant_message
