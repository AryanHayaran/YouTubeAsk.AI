import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db_session
from app.models.user import User
from app.schemas.video import VideoIngestRequest, VideoIngestResponse
from app.services.video_service import VideoService

router = APIRouter(prefix="/conversations/{conversation_id}/videos", tags=["videos"])


def get_video_service() -> VideoService:
    """Provide VideoService instance."""
    return VideoService()


@router.post(
    "",
    response_model=VideoIngestResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def add_video(
    conversation_id: uuid.UUID,
    payload: VideoIngestRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    video_service: Annotated[VideoService, Depends(get_video_service)],
) -> VideoIngestResponse:
    """Add a YouTube video to a conversation and queue asynchronous processing."""
    video = await video_service.add_video(
        session=session,
        user_id=current_user.id,
        conversation_id=conversation_id,
        youtube_url=payload.youtube_url,
    )
    return VideoIngestResponse.model_validate(video)
