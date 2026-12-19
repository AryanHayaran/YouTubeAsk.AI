import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.clients.embedding_client import EmbeddingClient
from app.clients.youtube_client import (
    PermanentProcessingError,
    TranscriptSegment,
    YouTubeClient,
)
from app.models.video import Video, VideoStatus
from app.services.vector_store import ChunkData, VectorStore

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TextChunk:
    """Intermediate timestamped text chunk before embedding generation."""

    chunk_index: int
    content: str
    start_time: float
    end_time: float


class VideoProcessingService:
    """Fetches metadata/transcripts, chunks text, generates embeddings, and updates status."""

    def __init__(
        self,
        youtube_client: YouTubeClient | None = None,
        embedding_client: EmbeddingClient | None = None,
        vector_store: VectorStore | None = None,
        max_chunk_chars: int = 1000,
    ) -> None:
        self._youtube_client = youtube_client or YouTubeClient()
        self._embedding_client = embedding_client or EmbeddingClient()
        self._vector_store = vector_store or VectorStore()
        self._max_chunk_chars = max_chunk_chars

    @staticmethod
    def clean_segments(segments: list[TranscriptSegment]) -> list[TranscriptSegment]:
        """Normalize whitespace and drop empty transcript segments."""
        cleaned: list[TranscriptSegment] = []
        for seg in segments:
            text = " ".join(seg.text.split())
            if not text:
                continue
            cleaned.append(
                TranscriptSegment(
                    text=text,
                    start=max(0.0, float(seg.start)),
                    duration=max(0.0, float(seg.duration)),
                )
            )
        return cleaned

    def create_chunks(self, segments: list[TranscriptSegment]) -> list[TextChunk]:
        """Group cleaned segments into timestamped chunks up to max_chunk_chars."""
        cleaned = self.clean_segments(segments)
        if not cleaned:
            raise PermanentProcessingError("Transcript contains no usable text.")

        chunks: list[TextChunk] = []
        current_texts: list[str] = []
        current_len = 0
        chunk_start = cleaned[0].start
        chunk_end = cleaned[0].start + cleaned[0].duration

        def _flush() -> None:
            if not current_texts:
                return
            safe_start = max(0.0, chunk_start)
            safe_end = max(safe_start + 0.01, chunk_end)
            chunks.append(
                TextChunk(
                    chunk_index=len(chunks),
                    content=" ".join(current_texts),
                    start_time=safe_start,
                    end_time=safe_end,
                )
            )

        for seg in cleaned:
            seg_end = seg.start + seg.duration
            projected_len = current_len + len(seg.text) + (1 if current_texts else 0)
            if current_texts and projected_len > self._max_chunk_chars:
                _flush()
                current_texts = [seg.text]
                current_len = len(seg.text)
                chunk_start = seg.start
                chunk_end = seg_end
            else:
                if not current_texts:
                    chunk_start = seg.start
                current_texts.append(seg.text)
                current_len = projected_len
                chunk_end = max(chunk_end, seg_end)

        _flush()
        return chunks

    @staticmethod
    def claim_video(
        session: Session,
        video_id: uuid.UUID,
        *,
        is_retry: bool = False,
    ) -> Video | None:
        """Atomically claim a video for processing; returns None if already claimed/done."""
        allowed_statuses = (
            [VideoStatus.QUEUED.value, VideoStatus.PROCESSING.value]
            if is_retry
            else [VideoStatus.QUEUED.value]
        )
        claimed_id = session.scalar(
            update(Video)
            .where(Video.id == video_id, Video.status.in_(allowed_statuses))
            .values(
                status=VideoStatus.PROCESSING.value,
                error_message=None,
                updated_at=datetime.now(UTC),
            )
            .returning(Video.id)
        )
        if claimed_id is None:
            session.rollback()
            return None

        session.commit()
        return session.scalar(select(Video).where(Video.id == claimed_id))

    @staticmethod
    def mark_failed(session: Session, video_id: uuid.UUID, error_message: str) -> None:
        """Mark a video as FAILED with a truncated error message."""
        session.execute(
            update(Video)
            .where(Video.id == video_id)
            .values(
                status=VideoStatus.FAILED.value,
                error_message=error_message[:2000],
                updated_at=datetime.now(UTC),
            )
        )
        session.commit()

    def process_video(
        self,
        session: Session,
        video_id: uuid.UUID,
        *,
        is_retry: bool = False,
    ) -> bool:
        """Claim and process a video end-to-end; returns True if processed, False if skipped."""
        video = self.claim_video(session=session, video_id=video_id, is_retry=is_retry)
        if video is None:
            logger.info("Skipping video=%s (already claimed or processed)", video_id)
            return False

        logger.info("Processing video=%s (youtube_id=%s)", video.id, video.youtube_video_id)
        title, channel_name = self._youtube_client.fetch_metadata(video.youtube_video_id)
        segments = self._youtube_client.fetch_transcript(video.youtube_video_id)
        text_chunks = self.create_chunks(segments)
        logger.debug("Created %d chunks for video=%s", len(text_chunks), video.id)
        embeddings = self._embedding_client.embed_texts_sync(
            [chunk.content for chunk in text_chunks]
        )

        chunk_data = [
            ChunkData(
                chunk_index=chunk.chunk_index,
                content=chunk.content,
                start_time=chunk.start_time,
                end_time=chunk.end_time,
                embedding=embedding,
            )
            for chunk, embedding in zip(text_chunks, embeddings, strict=True)
        ]

        self._vector_store.replace_video_chunks(
            session=session,
            video_id=video.id,
            chunks=chunk_data,
        )

        video.title = title
        video.channel_name = channel_name
        video.status = VideoStatus.READY.value
        video.error_message = None
        video.updated_at = datetime.now(UTC)
        session.commit()
        logger.info("Completed video=%s status=READY chunks=%d", video.id, len(chunk_data))
        return True
