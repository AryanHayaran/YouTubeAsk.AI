from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.redis import get_redis_manager

configure_logging(get_settings().LOG_LEVEL)
celery_app = get_redis_manager().celery_app
