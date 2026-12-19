import uuid
from functools import lru_cache

from celery import Celery

from app.core.config import get_settings

PROCESS_VIDEO_TASK_NAME = "app.workers.tasks.process_video"


class RedisManager:
    """Manages Redis broker configuration and Celery task enqueueing."""

    def __init__(self, broker_url: str, result_backend: str) -> None:
        self.broker_url = broker_url
        self.result_backend = result_backend
        self.celery_app = Celery(
            "youtubeask",
            broker=broker_url,
            backend=result_backend,
            include=["app.workers.tasks"],
        )
        self.celery_app.conf.update(
            task_serializer="json",
            accept_content=["json"],
            result_serializer="json",
            timezone="UTC",
            enable_utc=True,
            task_acks_late=True,
            task_reject_on_worker_lost=True,
            worker_prefetch_multiplier=1,
            broker_connection_retry_on_startup=True,
            worker_hijack_root_logger=False,
        )

    def enqueue_video_processing(self, video_id: uuid.UUID) -> None:
        """Enqueue a video_id for asynchronous transcript & embedding processing."""
        from app.core.logging import get_request_id

        correlation_id = get_request_id()
        headers = {"correlation_id": correlation_id} if correlation_id else None
        self.celery_app.send_task(
            PROCESS_VIDEO_TASK_NAME,
            args=[str(video_id)],
            headers=headers,
        )


@lru_cache
def get_redis_manager() -> RedisManager:
    """Return cached RedisManager configured from application settings."""
    settings = get_settings()
    return RedisManager(
        broker_url=settings.CELERY_BROKER_URL,
        result_backend=settings.CELERY_RESULT_BACKEND,
    )
