import logging
import re
import uuid
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlparse

from fastapi import status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException
from app.core.redis import RedisManager, get_redis_manager
from app.models.video import Video, VideoStatus
from app.services.conversation_service import ConversationService

logger = logging.getLogger(__name__)

MAX_VIDEOS_PER_CONVERSATION = 5
_YOUTUBE_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,20}$")
_YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "youtu.be",
    "www.youtu.be",
}


class VideoService:
    """Validates YouTube URLs, enforces limits, and queues videos for processing."""

    def __init__(
        self,
        conversation_service: ConversationService | None = None,
        redis_manager: RedisManager | None = None,
    ) -> None:
        self._conversation_service = conversation_service or ConversationService()
        self._redis_manager = redis_manager

    def _get_redis_manager(self) -> RedisManager:
        return self._redis_manager or get_redis_manager()

    @staticmethod
    def extract_youtube_video_id(youtube_url: str) -> str:
        """Validate a single-video YouTube URL and return its video ID."""
        parsed = urlparse(youtube_url.strip())
        if parsed.scheme not in {"http", "https"} or parsed.netloc.lower() not in _YOUTUBE_HOSTS:
            raise AppException(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INVALID_YOUTUBE_URL",
                message="URL must be a supported YouTube video URL.",
            )

        host = parsed.netloc.lower()
        path = parsed.path.rstrip("/")
        query = parse_qs(parsed.query)

        # Reject playlist URLs explicitly
        if path == "/playlist" or ("list" in query and "v" not in query and "youtu.be" not in host):
            raise AppException(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INVALID_YOUTUBE_URL",
                message="Playlists are not supported; please provide a single YouTube video URL.",
            )

        video_id: str | None = None
        if "youtu.be" in host:
            segment = path.lstrip("/").split("/")[0] if path else ""
            video_id = segment or None
        elif path == "/watch":
            video_id = query.get("v", [None])[0]
        elif path.startswith(("/shorts/", "/embed/")):
            parts = [p for p in path.split("/") if p]
            if len(parts) >= 2:
                video_id = parts[1]

        if not video_id or not _YOUTUBE_VIDEO_ID_RE.match(video_id):
            raise AppException(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INVALID_YOUTUBE_URL",
                message="Could not extract a valid YouTube video ID from the URL.",
            )

        return video_id

    async def add_video(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        youtube_url: str,
    ) -> Video:
        """Validate constraints, insert QUEUED video record, and enqueue Celery task."""
        conversation = await self._conversation_service.get_conversation(
            session=session,
            user_id=user_id,
            conversation_id=conversation_id,
        )

        youtube_video_id = self.extract_youtube_video_id(youtube_url)

        existing = await session.scalar(
            select(Video).where(
                Video.conversation_id == conversation_id,
                Video.youtube_video_id == youtube_video_id,
            )
        )
        if existing is not None:
            logger.warning("Video rejected: duplicate (youtube_id=%s)", youtube_video_id)
            raise AppException(
                status_code=status.HTTP_409_CONFLICT,
                code="DUPLICATE_VIDEO",
                message="This video has already been added to the conversation.",
            )

        video_count = await session.scalar(
            select(func.count()).select_from(Video).where(Video.conversation_id == conversation_id)
        )
        if (video_count or 0) >= MAX_VIDEOS_PER_CONVERSATION:
            logger.warning(
                "Video rejected: 5-video limit reached (conversation_id=%s)",
                conversation_id,
            )
            raise AppException(
                status_code=status.HTTP_409_CONFLICT,
                code="VIDEO_LIMIT_REACHED",
                message=f"A conversation can contain at most {MAX_VIDEOS_PER_CONVERSATION} videos.",
            )

        video = Video(
            conversation_id=conversation_id,
            youtube_video_id=youtube_video_id,
            title=None,
            channel_name=None,
            status=VideoStatus.QUEUED.value,
        )
        conversation.updated_at = datetime.now(UTC)
        session.add(video)

        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            raise AppException(
                status_code=status.HTTP_409_CONFLICT,
                code="DUPLICATE_VIDEO",
                message="This video has already been added to the conversation.",
            ) from exc

        await session.refresh(video)
        self._get_redis_manager().enqueue_video_processing(video.id)
        logger.info("Video queued (video_id=%s, youtube_id=%s)", video.id, youtube_video_id)
        return video
