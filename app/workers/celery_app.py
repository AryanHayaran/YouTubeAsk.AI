from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.redis import get_redis_manager

settings = get_settings()
configure_logging(settings.LOG_LEVEL, settings.LOG_FILE)
celery_app = get_redis_manager().celery_app
