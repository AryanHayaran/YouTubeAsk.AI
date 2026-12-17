import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ConversationCreateRequest(BaseModel):
    """Request body for creating a conversation."""

    title: str | None = Field(default=None, max_length=255)


class ConversationSummary(BaseModel):
    """Basic conversation representation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str | None
    created_at: datetime
    updated_at: datetime


class ConversationListResponse(BaseModel):
    """Response body for listing user conversations."""

    conversations: list[ConversationSummary]


class ConversationVideoItem(BaseModel):
    """Video summary nested inside conversation details."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    youtube_video_id: str
    title: str | None
    channel_name: str | None
    status: str
    error_message: str | None
    created_at: datetime


class ConversationDetailResponse(BaseModel):
    """Response body for individual conversation details with attached videos."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str | None
    created_at: datetime
    updated_at: datetime
    videos: list[ConversationVideoItem]
