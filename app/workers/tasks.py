import logging
import uuid

from app.clients.youtube_client import PermanentProcessingError, TransientProcessingError
from app.core.database import get_database_manager
from app.core.redis import PROCESS_VIDEO_TASK_NAME
from app.services.video_processing_service import VideoProcessingService
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(
    bind=True,
    name=PROCESS_VIDEO_TASK_NAME,
    max_retries=3,
    acks_late=True,
)
def process_video(self, video_id: str) -> str:
    """Celery task to fetch metadata/transcript, chunk, embed, and store vectors."""
    parsed_id = uuid.UUID(video_id)
    db_manager = get_database_manager()
    service = VideoProcessingService()
    is_retry = self.request.retries > 0

    with db_manager.create_sync_session() as session:
        try:
            processed = service.process_video(
                session=session,
                video_id=parsed_id,
                is_retry=is_retry,
            )
            return "processed" if processed else "skipped"
        except PermanentProcessingError as exc:
            logger.warning("Permanent processing failure for video %s: %s", video_id, exc)
            session.rollback()
            service.mark_failed(session=session, video_id=parsed_id, error_message=str(exc))
            return "failed"
        except TransientProcessingError as exc:
            session.rollback()
            if self.request.retries >= self.max_retries:
                logger.error("Retries exhausted for video %s: %s", video_id, exc)
                service.mark_failed(
                    session=session,
                    video_id=parsed_id,
                    error_message=f"Processing failed after retries: {exc}",
                )
                return "failed"

            countdown = 5 * (2**self.request.retries)
            logger.warning(
                "Transient processing failure for video %s (retry %s/%s in %ss): %s",
                video_id,
                self.request.retries + 1,
                self.max_retries,
                countdown,
                exc,
            )
            raise self.retry(exc=exc, countdown=countdown) from exc
        except Exception as exc:
            logger.exception("Unexpected processing failure for video %s", video_id)
            session.rollback()
            service.mark_failed(
                session=session,
                video_id=parsed_id,
                error_message=f"Unexpected processing error: {exc}",
            )
            return "failed"
