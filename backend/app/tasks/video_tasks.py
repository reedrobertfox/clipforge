from sqlalchemy import select

from app.celery_app import celery_app
from app.db.session import SessionLocal
from app.models.enums import JobStatus
from app.models.video import Video
from app.services.progress import publish_progress
from app.services.video_pipeline import VideoPipeline


@celery_app.task(name="app.tasks.video_tasks.process_video")
def process_video(video_id: int) -> None:
    """Celery entry point that executes the full Step 3 AI video pipeline."""
    db = SessionLocal()
    try:
        video = db.scalar(select(Video).where(Video.id == video_id))
        if video is None:
            return

        publish_progress(video_id, "queued", 1, "Video job accepted by worker")
        pipeline = VideoPipeline(db=db, video=video)
        pipeline.run()
    except Exception as exc:
        db.rollback()
        video = db.scalar(select(Video).where(Video.id == video_id))
        if video is not None:
            video.status = JobStatus.FAILED
            video.progress = 100
            db.add(video)
            db.commit()
        publish_progress(video_id, "failed", 100, f"Worker failed: {exc}")
        raise
    finally:
        db.close()
