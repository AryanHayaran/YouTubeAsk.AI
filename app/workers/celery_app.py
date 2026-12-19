from app.core.redis import get_redis_manager

celery_app = get_redis_manager().celery_app
