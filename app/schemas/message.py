import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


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


class MessageHistoryResponse(BaseModel):
    """Paginated message history response."""

    messages: list[MessageItem]
    pagination: PaginationMeta
