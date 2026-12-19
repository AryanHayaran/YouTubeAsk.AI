import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AskQuestionRequest(BaseModel):
    """Request body for asking a question in a conversation."""

    content: str = Field(min_length=1, max_length=4000)

    @field_validator("content")
    @classmethod
    def content_must_not_be_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Message content must not be empty.")
        return stripped


class CitationItem(BaseModel):
    """Source video chunk citation for an assistant answer."""

    video_id: uuid.UUID
    chunk_id: uuid.UUID
    start_time: float
    end_time: float


class MessageItem(BaseModel):
    """Message representation in conversation history."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role: str
    content: str
    citations: list[CitationItem] | None = None
    created_at: datetime


class PaginationMeta(BaseModel):
    """Cursor-based pagination metadata."""

    limit: int
    next_cursor: str | None
    has_more: bool


class UserMessageSummary(BaseModel):
    """User message returned in ask-question response."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role: str
    content: str
    created_at: datetime


class AssistantMessageSummary(BaseModel):
    """Assistant message with citations returned in ask-question response."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role: str
    content: str
    citations: list[CitationItem] | None = None
    created_at: datetime


class AskQuestionResponse(BaseModel):
    """Response body for POST /conversations/{conversation_id}/messages."""

    user_message: UserMessageSummary
    assistant_message: AssistantMessageSummary


class MessageHistoryResponse(BaseModel):
    """Paginated message history response."""

    messages: list[MessageItem]
    pagination: PaginationMeta
