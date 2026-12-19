import uuid
from dataclasses import dataclass

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.models.transcript_chunk import TranscriptChunk


@dataclass(frozen=True)
class ChunkData:
    """Processed transcript chunk with timestamps and embedding vector."""

    chunk_index: int
    content: str
    start_time: float
    end_time: float
    embedding: list[float]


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
