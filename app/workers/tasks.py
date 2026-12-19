import logging
import time
import uuid

from app.clients.youtube_client import PermanentProcessingError, TransientProcessingError
from app.core.database import get_database_manager
from app.core.logging import reset_request_id, set_request_id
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
    headers = getattr(self.request, "headers", None) or {}
    correlation_id = headers.get("correlation_id") or self.request.id or uuid.uuid4().hex
    token = set_request_id(correlation_id)
    start = time.perf_counter()

    parsed_id = uuid.UUID(video_id)
    db_manager = get_database_manager()
    service = VideoProcessingService()
    is_retry = self.request.retries > 0

    try:
        with db_manager.create_sync_session() as session:
            try:
                processed = service.process_video(
                    session=session,
                    video_id=parsed_id,
                    is_retry=is_retry,
                )
                duration_ms = round((time.perf_counter() - start) * 1000, 1)
                outcome = "processed" if processed else "skipped"
                logger.info(
                    "Task process_video %s (video_id=%s, %.1fms) [corr=%s]",
                    outcome,
                    video_id,
                    duration_ms,
                    correlation_id,
                )
                return outcome
            except PermanentProcessingError as exc:
                logger.warning(
                    "Video processing failed permanently (video_id=%s): %s [corr=%s]",
                    video_id,
                    exc,
                    correlation_id,
                )
                session.rollback()
                service.mark_failed(session=session, video_id=parsed_id, error_message=str(exc))
                return "failed"
            except TransientProcessingError as exc:
                session.rollback()
                if self.request.retries >= self.max_retries:
                    logger.error(
                        "Video processing retries exhausted (video_id=%s): %s [corr=%s]",
                        video_id,
                        exc,
                        correlation_id,
                    )
                    service.mark_failed(
                        session=session,
                        video_id=parsed_id,
                        error_message=f"Processing failed after retries: {exc}",
                    )
                    return "failed"

                countdown = 5 * (2**self.request.retries)
                logger.warning(
                    "Video processing retry %d/%d in %ds (video_id=%s): %s [corr=%s]",
                    self.request.retries + 1,
                    self.max_retries,
                    countdown,
                    video_id,
                    exc,
                    correlation_id,
                )
                raise self.retry(exc=exc, countdown=countdown) from exc
            except Exception as exc:
                logger.exception(
                    "Unexpected error processing video (video_id=%s) [corr=%s]",
                    video_id,
                    correlation_id,
                )
                session.rollback()
                service.mark_failed(
                    session=session,
                    video_id=parsed_id,
                    error_message=f"Unexpected processing error: {exc}",
                )
                return "failed"
    finally:
        reset_request_id(token)
