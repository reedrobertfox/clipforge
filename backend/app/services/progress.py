import json

from redis import Redis

from app.core.config import get_settings


def publish_progress(video_id: int, stage: str, progress: int, message: str) -> None:
    """Publish processing events for WebSocket subscribers."""
    settings = get_settings()
    channel = f"video_progress_{video_id}"
    payload = {
        "stage": stage,
        "progress": progress,
        "message": message,
    }
    redis_client = Redis.from_url(settings.redis_url, decode_responses=True)
    try:
        redis_client.publish(channel, json.dumps(payload))
    finally:
        redis_client.close()
