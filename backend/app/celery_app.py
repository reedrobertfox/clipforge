from celery import Celery

from app.core.config import get_settings


settings = get_settings()

celery_app = Celery(
    "clipforge",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["app.tasks.video_tasks"],
)

# Hard resource cap for the target VPS: one worker process only.
celery_app.conf.update(
    task_track_started=True,
    worker_concurrency=1,
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
)
