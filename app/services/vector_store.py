import uuid
from dataclasses import dataclass

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.models.transcript_chunk import TranscriptChunk
from app.models.video import Video, VideoStatus


@dataclass(frozen=True)
class ChunkData:
    """Processed transcript chunk with timestamps and embedding vector."""

    chunk_index: int
    content: str
    start_time: float
    end_time: float
    embedding: list[float]


@dataclass(frozen=True)
class RetrievedChunk:
    """Retrieved transcript chunk with source video metadata and similarity distance."""

    chunk_id: uuid.UUID
    video_id: uuid.UUID
    video_title: str | None
    content: str
    start_time: float
    end_time: float
    distance: float


class VectorStore:
    """Stores transcript embeddings and performs pgvector similarity searches."""

    def replace_video_chunks(
        self,
        session: Session,
        video_id: uuid.UUID,
        chunks: list[ChunkData],
    ) -> None:
        """Idempotently replace all transcript chunks for a video."""
        session.execute(delete(TranscriptChunk).where(TranscriptChunk.video_id == video_id))
        records = [
            TranscriptChunk(
                video_id=video_id,
                chunk_index=chunk.chunk_index,
                content=chunk.content,
                start_time=chunk.start_time,
                end_time=chunk.end_time,
                embedding=chunk.embedding,
            )
            for chunk in chunks
        ]
        session.add_all(records)

    async def search_similar_chunks(
        self,
        session: AsyncSession,
        conversation_id: uuid.UUID,
        query_embedding: list[float],
        top_k: int = 5,
        max_distance: float | None = None,
    ) -> list[RetrievedChunk]:
        """Return top_k most similar chunks from READY videos in the conversation."""
        distance_expr = TranscriptChunk.embedding.cosine_distance(query_embedding)
        filters = [
            Video.conversation_id == conversation_id,
            Video.status == VideoStatus.READY.value,
        ]
        if max_distance is not None:
            filters.append(distance_expr <= max_distance)

        stmt = (
            select(
                TranscriptChunk.id,
                TranscriptChunk.video_id,
                Video.title,
                TranscriptChunk.content,
                TranscriptChunk.start_time,
                TranscriptChunk.end_time,
                distance_expr.label("distance"),
            )
            .join(Video, TranscriptChunk.video_id == Video.id)
            .where(*filters)
            .order_by(distance_expr.asc())
            .limit(top_k)
        )
        rows = (await session.execute(stmt)).all()
        return [
            RetrievedChunk(
                chunk_id=row.id,
                video_id=row.video_id,
                video_title=row.title,
                content=row.content,
                start_time=float(row.start_time),
                end_time=float(row.end_time),
                distance=float(row.distance),
            )
            for row in rows
        ]
