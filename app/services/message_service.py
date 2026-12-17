import base64
import json
import uuid
from datetime import datetime

from fastapi import status
from sqlalchemy import desc, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException
from app.models.message import Message
from app.services.conversation_service import ConversationService


class MessageService:
    """Fetches paginated conversation message history."""

    def __init__(self, conversation_service: ConversationService | None = None) -> None:
        self._conversation_service = conversation_service or ConversationService()

    @staticmethod
    def encode_cursor(created_at: datetime, message_id: uuid.UUID) -> str:
        """Encode (created_at, id) into an opaque URL-safe base64 cursor."""
        payload = json.dumps(
            {"created_at": created_at.isoformat(), "id": str(message_id)},
            separators=(",", ":"),
        ).encode("utf-8")
        return base64.urlsafe_b64encode(payload).decode("ascii")

    @staticmethod
    def decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
        """Decode cursor string into (created_at, id) or raise 400 INVALID_CURSOR."""
        try:
            raw = base64.urlsafe_b64decode(cursor.encode("ascii"))
            data = json.loads(raw.decode("utf-8"))
            created_at = datetime.fromisoformat(data["created_at"])
            message_id = uuid.UUID(data["id"])
            return created_at, message_id
        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
            raise AppException(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INVALID_CURSOR",
                message="Invalid pagination cursor.",
            ) from exc

    async def get_message_history(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        limit: int = 20,
        before: str | None = None,
    ) -> tuple[list[Message], str | None, bool]:
        """Fetch older messages before cursor, returning chronological page + pagination."""
        await self._conversation_service.get_conversation(
            session=session,
            user_id=user_id,
            conversation_id=conversation_id,
        )

        stmt = select(Message).where(Message.conversation_id == conversation_id)

        if before is not None:
            cursor_created_at, cursor_id = self.decode_cursor(before)
            stmt = stmt.where(
                tuple_(Message.created_at, Message.id) < (cursor_created_at, cursor_id)
            )

        stmt = stmt.order_by(desc(Message.created_at), desc(Message.id)).limit(limit + 1)

        result = await session.scalars(stmt)
        rows = list(result.all())

        has_more = len(rows) > limit
        page_rows = rows[:limit]

        next_cursor = (
            self.encode_cursor(page_rows[-1].created_at, page_rows[-1].id)
            if has_more and page_rows
            else None
        )

        # Return page in chronological order (oldest -> newest)
        page_rows.reverse()
        return page_rows, next_cursor, has_more
