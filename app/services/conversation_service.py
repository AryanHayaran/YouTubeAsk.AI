import logging
import uuid

from fastapi import status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import AppException
from app.models.conversation import Conversation

logger = logging.getLogger(__name__)


class ConversationService:
    """Creates, fetches, and deletes user-owned conversations."""

    async def create_conversation(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        title: str | None = None,
    ) -> Conversation:
        """Create a new conversation belonging to user_id."""
        conversation = Conversation(
            user_id=user_id,
            title=title,
        )
        session.add(conversation)
        await session.commit()
        await session.refresh(conversation)
        logger.info("Created conversation=%s for user=%s", conversation.id, user_id)
        return conversation

    async def list_conversations(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
    ) -> list[Conversation]:
        """List user's conversations ordered by most recently updated first."""
        stmt = (
            select(Conversation)
            .where(Conversation.user_id == user_id)
            .order_by(desc(Conversation.updated_at), desc(Conversation.created_at))
        )
        result = await session.scalars(stmt)
        return list(result.all())

    async def get_conversation(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        *,
        include_videos: bool = False,
    ) -> Conversation:
        """Fetch a conversation owned by user_id or raise 404 RESOURCE_NOT_FOUND."""
        stmt = select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == user_id,
        )
        if include_videos:
            stmt = stmt.options(selectinload(Conversation.videos))

        conversation = await session.scalar(stmt)
        if conversation is None:
            raise AppException(
                status_code=status.HTTP_404_NOT_FOUND,
                code="RESOURCE_NOT_FOUND",
                message="Conversation not found.",
            )

        if include_videos:
            conversation.videos.sort(key=lambda video: video.created_at)

        return conversation

    async def delete_conversation(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> None:
        """Delete a conversation owned by user_id (cascades to videos, chunks, messages)."""
        conversation = await self.get_conversation(
            session=session,
            user_id=user_id,
            conversation_id=conversation_id,
        )
        await session.delete(conversation)
        await session.commit()
        logger.info("Deleted conversation=%s for user=%s", conversation_id, user_id)
