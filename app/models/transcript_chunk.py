import uuid
from typing import TYPE_CHECKING

from pgvector.sqlalchemy import Vector
from sqlalchemy import CheckConstraint, Float, ForeignKey, Index, Integer, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.config import get_settings
from app.models.base import Base

if TYPE_CHECKING:
    from app.models.video import Video

_EMBEDDING_DIM = get_settings().EMBEDDING_DIMENSION


class TranscriptChunk(Base):
    """Timestamped transcript segment and its vector embedding."""

    __tablename__ = "transcript_chunks"
    __table_args__ = (
        UniqueConstraint(
            "video_id",
            "chunk_index",
            name="uq_transcript_chunks_video_chunk_index",
        ),
        CheckConstraint("chunk_index >= 0", name="ck_transcript_chunks_chunk_index_non_negative"),
        CheckConstraint("start_time >= 0", name="ck_transcript_chunks_start_time_non_negative"),
        CheckConstraint("end_time > start_time", name="ck_transcript_chunks_end_after_start"),
        Index(
            "ix_transcript_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    video_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("videos.id", ondelete="CASCADE"),
        nullable=False,
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    start_time: Mapped[float] = mapped_column(Float, nullable=False)
    end_time: Mapped[float] = mapped_column(Float, nullable=False)
    embedding: Mapped[list[float]] = mapped_column(Vector(_EMBEDDING_DIM), nullable=False)

    video: Mapped["Video"] = relationship(back_populates="transcript_chunks")
