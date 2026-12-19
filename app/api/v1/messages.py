import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db_session
from app.models.user import User
from app.schemas.message import (
    AskQuestionRequest,
    AskQuestionResponse,
    AssistantMessageSummary,
    MessageHistoryResponse,
    MessageItem,
    PaginationMeta,
    UserMessageSummary,
)
from app.services.message_service import MessageService
from app.services.qa_service import QuestionAnsweringService

router = APIRouter(prefix="/conversations/{conversation_id}/messages", tags=["messages"])


def get_message_service() -> MessageService:
    """Provide MessageService instance."""
    return MessageService()


def get_qa_service() -> QuestionAnsweringService:
    """Provide QuestionAnsweringService instance."""
    return QuestionAnsweringService()


@router.post(
    "",
    response_model=AskQuestionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def ask_question(
    conversation_id: uuid.UUID,
    payload: AskQuestionRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    qa_service: Annotated[QuestionAnsweringService, Depends(get_qa_service)],
) -> AskQuestionResponse:
    """Ask a question about READY videos in the conversation and get an AI answer."""
    user_message, assistant_message = await qa_service.ask_question(
        session=session,
        user_id=current_user.id,
        conversation_id=conversation_id,
        content=payload.content,
    )
    return AskQuestionResponse(
        user_message=UserMessageSummary.model_validate(user_message),
        assistant_message=AssistantMessageSummary.model_validate(assistant_message),
    )


@router.get(
    "",
    response_model=MessageHistoryResponse,
    status_code=status.HTTP_200_OK,
)
async def get_message_history(
    conversation_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    message_service: Annotated[MessageService, Depends(get_message_service)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    before: Annotated[str | None, Query()] = None,
) -> MessageHistoryResponse:
    """Fetch conversation message history with cursor-based pagination."""
    messages, next_cursor, has_more = await message_service.get_message_history(
        session=session,
        user_id=current_user.id,
        conversation_id=conversation_id,
        limit=limit,
        before=before,
    )
    return MessageHistoryResponse(
        messages=[MessageItem.model_validate(msg) for msg in messages],
        pagination=PaginationMeta(
            limit=limit,
            next_cursor=next_cursor,
            has_more=has_more,
        ),
    )
