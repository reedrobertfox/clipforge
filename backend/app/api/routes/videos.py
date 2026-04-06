import json
import asyncio
from pathlib import Path
from uuid import uuid4

import redis.asyncio as redis_async
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, WebSocket, WebSocketDisconnect, status
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.celery_app import celery_app
from app.core.config import get_settings
from app.db.session import SessionLocal, get_db
from app.models.enums import JobStatus, SourceType
from app.models.user import User
from app.models.video import Video
from app.schemas.video import VideoCreateResponse, VideoGenerateForm
from app.services.security import decode_access_token


router = APIRouter(prefix="/videos", tags=["videos"])


def _parse_json_form(raw_value: str | None, field_name: str) -> dict:
    if not raw_value:
        return {}
    try:
        parsed = json.loads(raw_value)
        if not isinstance(parsed, dict):
            raise ValueError
        return parsed
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"{field_name} must be a valid JSON object") from exc


@router.post("/generate", response_model=VideoCreateResponse, status_code=status.HTTP_202_ACCEPTED)
async def generate_video(
    youtube_url: str | None = Form(default=None),
    generation_settings: str | None = Form(default=None),
    subtitle_config: str | None = Form(default=None),
    uniquization_settings: str | None = Form(default=None),
    file: UploadFile | None = File(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> VideoCreateResponse:
    if not youtube_url and file is None:
        raise HTTPException(status_code=400, detail="Provide either youtube_url or file")
    if youtube_url and file is not None:
        raise HTTPException(status_code=400, detail="Provide only one source: youtube_url or file")

    try:
        parsed_form = VideoGenerateForm(
            youtube_url=youtube_url,
            generation_settings=_parse_json_form(generation_settings, "generation_settings"),
            subtitle_config=_parse_json_form(subtitle_config, "subtitle_config"),
            uniquization_settings=_parse_json_form(uniquization_settings, "uniquization_settings"),
        )
    except ValidationError as exc:
        # Keep API errors consistent for frontend form rendering.
        raise HTTPException(status_code=422, detail=exc.errors()) from exc

    settings = get_settings()
    upload_path: str | None = None

    if file is not None:
        safe_name = Path(file.filename or "upload.mp4").name
        unique_name = f"{uuid4().hex}_{safe_name}"
        user_dir = settings.uploads_dir / str(current_user.id)
        user_dir.mkdir(parents=True, exist_ok=True)
        destination = user_dir / unique_name
        # Stream in chunks to avoid loading large uploads fully into memory.
        with destination.open("wb") as out_file:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                out_file.write(chunk)
        await file.close()
        upload_path = str(destination)

    source_type = SourceType.URL if parsed_form.youtube_url else SourceType.LOCAL

    video = Video(
        user_id=current_user.id,
        source_type=source_type,
        local_path=upload_path or parsed_form.youtube_url,
        status=JobStatus.PENDING,
        progress=0,
        generation_settings=parsed_form.generation_settings,
        subtitle_config=parsed_form.subtitle_config,
        uniquization_settings=parsed_form.uniquization_settings,
    )
    db.add(video)
    db.flush()
    db.refresh(video)
    db.commit()

    celery_app.send_task("app.tasks.video_tasks.process_video", kwargs={"video_id": video.id})

    return VideoCreateResponse(id=video.id, status=video.status.value, progress=video.progress)


@router.websocket("/ws/{video_id}")
async def video_progress_ws(websocket: WebSocket, video_id: int) -> None:
    """
    WebSocket bridge from Redis Pub/Sub to frontend clients.

    Clients must pass token query parameter for auth:
    /api/videos/ws/{video_id}?token=<jwt>
    """

    token = websocket.query_params.get("token")
    if token is None:
        await websocket.close(code=1008, reason="Missing token")
        return

    user_id = decode_access_token(token)
    if user_id is None:
        await websocket.close(code=1008, reason="Invalid token")
        return
    try:
        parsed_user_id = int(user_id)
    except ValueError:
        await websocket.close(code=1008, reason="Invalid token subject")
        return

    db = SessionLocal()
    try:
        user = db.get(User, parsed_user_id)
        if user is None:
            await websocket.close(code=1008, reason="User not found")
            return

        video = db.scalar(select(Video).where(Video.id == video_id))
        if video is None:
            await websocket.close(code=1008, reason="Video not found")
            return

        if video.user_id != user.id and not user.is_admin:
            await websocket.close(code=1008, reason="Forbidden")
            return
    finally:
        db.close()

    await websocket.accept()

    settings = get_settings()
    redis_client = redis_async.from_url(settings.redis_url, decode_responses=True)
    pubsub = redis_client.pubsub()
    channel = f"video_progress_{video_id}"
    await pubsub.subscribe(channel)

    try:
        while True:
            message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
            if message and message.get("type") == "message":
                await websocket.send_text(message["data"])
            await asyncio.sleep(0.05)
    except WebSocketDisconnect:
        pass
    finally:
        await pubsub.unsubscribe(channel)
        await pubsub.aclose()
        await redis_client.aclose()
