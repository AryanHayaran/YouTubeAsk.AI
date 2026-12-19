import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class VideoIngestRequest(BaseModel):
    """Request body for adding a YouTube video to a conversation."""

    youtube_url: str = Field(min_length=1, max_length=2048)


class VideoIngestResponse(BaseModel):
    """Response body returned immediately (202 Accepted) after queueing a video."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    conversation_id: uuid.UUID
    youtube_video_id: str
    title: str | None
    channel_name: str | None
    status: str
    created_at: datetime
