import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db_session
from app.models.user import User
from app.schemas.conversation import (
    ConversationCreateRequest,
    ConversationDetailResponse,
    ConversationListResponse,
    ConversationSummary,
)
from app.services.conversation_service import ConversationService

router = APIRouter(prefix="/conversations", tags=["conversations"])


def get_conversation_service() -> ConversationService:
    """Provide ConversationService instance."""
    return ConversationService()


@router.post(
    "",
    response_model=ConversationSummary,
    status_code=status.HTTP_201_CREATED,
)
async def create_conversation(
    payload: ConversationCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    conversation_service: Annotated[ConversationService, Depends(get_conversation_service)],
) -> ConversationSummary:
    """Create a new conversation for the authenticated user."""
    conversation = await conversation_service.create_conversation(
        session=session,
        user_id=current_user.id,
        title=payload.title,
    )
    return ConversationSummary.model_validate(conversation)


@router.get(
    "",
    response_model=ConversationListResponse,
    status_code=status.HTTP_200_OK,
)
async def list_conversations(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    conversation_service: Annotated[ConversationService, Depends(get_conversation_service)],
) -> ConversationListResponse:
    """Fetch all conversations belonging to the authenticated user."""
    conversations = await conversation_service.list_conversations(
        session=session,
        user_id=current_user.id,
    )
    return ConversationListResponse(
        conversations=[ConversationSummary.model_validate(conv) for conv in conversations]
    )


@router.get(
    "/{conversation_id}",
    response_model=ConversationDetailResponse,
    status_code=status.HTTP_200_OK,
)
async def get_conversation(
    conversation_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    conversation_service: Annotated[ConversationService, Depends(get_conversation_service)],
) -> ConversationDetailResponse:
    """Fetch a single conversation and its attached videos."""
    conversation = await conversation_service.get_conversation(
        session=session,
        user_id=current_user.id,
        conversation_id=conversation_id,
        include_videos=True,
    )
    return ConversationDetailResponse.model_validate(conversation)


@router.delete(
    "/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_conversation(
    conversation_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    conversation_service: Annotated[ConversationService, Depends(get_conversation_service)],
) -> Response:
    """Delete a conversation belonging to the authenticated user."""
    await conversation_service.delete_conversation(
        session=session,
        user_id=current_user.id,
        conversation_id=conversation_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
