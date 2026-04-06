import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import cv2
import mediapipe as mp
import requests
from faster_whisper import WhisperModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.clip import Clip
from app.models.enums import JobStatus, SourceType
from app.models.system_settings import SystemSettings
from app.models.video import Video
from app.services.progress import publish_progress


@dataclass
class WordTimestamp:
    start: float
    end: float
    word: str


class VideoPipeline:
    """
    CPU-optimized video processing pipeline for ClipForge.

    Important VPS constraints enforced in this implementation:
    - faster-whisper runs on CPU with compute_type=int8
    - FFmpeg render uses -threads 2 and -preset superfast
    - MediaPipe samples about 10 frames per clip (not every frame)
    """

    def __init__(self, db: Session, video: Video) -> None:
        self.db = db
        self.video = video
        self.settings = get_settings()

        self._workspace_dir = self.settings.uploads_dir / "processed" / str(self.video.id)
        self._clips_dir = self._workspace_dir / "clips"
        self._subs_dir = self._workspace_dir / "subtitles"
        self._workspace_dir.mkdir(parents=True, exist_ok=True)
        self._clips_dir.mkdir(parents=True, exist_ok=True)
        self._subs_dir.mkdir(parents=True, exist_ok=True)

    def run(self) -> None:
        """Run the full pipeline and keep DB/progress updates in sync."""
        self._set_video_state(JobStatus.PROCESSING, 2, "starting", "Worker started video pipeline")

        source_path = self._resolve_source_video()
        self._set_video_state(JobStatus.PROCESSING, 20, "source_ready", "Source video prepared")

        transcript_text, words = self._transcribe_video(source_path)
        self._set_video_state(JobStatus.PROCESSING, 45, "transcribed", "Transcription complete")

        source_duration = self._get_video_duration_seconds(source_path)
        clips_count = int(self.video.generation_settings.get("clips_count", 1))
        clip_duration = int(self.video.generation_settings.get("duration", 30))

        moments = self._analyze_viral_moments(
            transcript_text=transcript_text,
            video_duration=source_duration,
            clips_count=clips_count,
            default_clip_duration=clip_duration,
        )
        self._set_video_state(JobStatus.PROCESSING, 60, "analysis_done", "AI selected candidate moments")

        completed_clips = 0
        total = max(len(moments), 1)

        for idx, moment in enumerate(moments, start=1):
            clip = Clip(
                video_id=self.video.id,
                status=JobStatus.PROCESSING,
                start_time=float(moment["start"]),
                end_time=float(moment["end"]),
                format="9:16",
                title=moment.get("title"),
                description=moment.get("description"),
                hashtags=moment.get("hashtags", []),
            )
            self.db.add(clip)
            self.db.commit()
            self.db.refresh(clip)

            try:
                center_x = self._estimate_face_center_x(
                    video_path=source_path,
                    start_seconds=clip.start_time,
                    end_seconds=clip.end_time,
                )
                ass_path = self._build_ass_subtitles(
                    words=words,
                    clip_start=clip.start_time,
                    clip_end=clip.end_time,
                    clip_id=clip.id,
                )
                clip_path = self._render_clip(
                    video_path=source_path,
                    clip_id=clip.id,
                    clip_start=clip.start_time,
                    clip_end=clip.end_time,
                    face_center_x=center_x,
                    subtitle_file=ass_path,
                )

                clip.file_path = str(clip_path)
                clip.status = JobStatus.COMPLETED
                completed_clips += 1
            except Exception as exc:
                clip.status = JobStatus.FAILED
                if not clip.description:
                    clip.description = f"Rendering failed: {exc}"
            finally:
                self.db.commit()

            clip_progress = 60 + int((idx / total) * 38)
            self._set_video_state(
                JobStatus.PROCESSING,
                clip_progress,
                "rendering",
                f"Rendered {idx}/{total} clips",
            )

        if completed_clips == 0:
            self._set_video_state(JobStatus.FAILED, 100, "failed", "No clips were rendered successfully")
            raise RuntimeError("Pipeline finished without any successful clips")

        self._set_video_state(JobStatus.COMPLETED, 100, "completed", "Video pipeline completed")

    def _set_video_state(self, status: JobStatus, progress: int, stage: str, message: str) -> None:
        """Persist state changes and publish them to Redis for WebSocket consumers."""
        self.video.status = status
        self.video.progress = max(0, min(progress, 100))
        self.db.add(self.video)
        self.db.commit()
        publish_progress(self.video.id, stage, self.video.progress, message)

    def _resolve_source_video(self) -> Path:
        """
        Resolve source input to a local file path.

        - URL source: downloads with yt-dlp into pipeline workspace.
        - Local source: validates existing uploaded file path.
        """
        if self.video.source_type == SourceType.LOCAL:
            if not self.video.local_path:
                raise ValueError("Local source video path is missing")
            local_path = Path(self.video.local_path)
            if not local_path.exists():
                raise FileNotFoundError(f"Uploaded video not found: {local_path}")
            return local_path

        if not self.video.local_path:
            raise ValueError("URL source is missing")

        output_path = self._workspace_dir / f"source_{self.video.id}.mp4"
        self._download_with_ytdlp(url=self.video.local_path, output_path=output_path)
        return output_path

    def _download_with_ytdlp(self, url: str, output_path: Path) -> None:
        """Download remote video using yt-dlp with mp4 preference for FFmpeg compatibility."""
        publish_progress(self.video.id, "downloading", 8, "Downloading source via yt-dlp")
        command = [
            "yt-dlp",
            "-f",
            "mp4/bestvideo+bestaudio/best",
            "--merge-output-format",
            "mp4",
            "-o",
            str(output_path),
            url,
        ]
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        if result.returncode != 0:
            raise RuntimeError(f"yt-dlp failed: {result.stderr.strip() or result.stdout.strip()}")

    def _transcribe_video(self, source_path: Path) -> tuple[str, list[WordTimestamp]]:
        """
        Transcribe speech with faster-whisper using CPU-only int8 mode.

        word_timestamps=True is required for subtitle generation.
        """
        publish_progress(self.video.id, "transcribing", 30, "Transcribing audio with faster-whisper")
        model = WhisperModel("small", device="cpu", compute_type="int8")
        segments, _info = model.transcribe(
            str(source_path),
            word_timestamps=True,
            vad_filter=True,
        )

        transcript_chunks: list[str] = []
        words: list[WordTimestamp] = []

        for segment in segments:
            segment_text = (segment.text or "").strip()
            if segment_text:
                transcript_chunks.append(segment_text)
            if not segment.words:
                continue

            for token in segment.words:
                if token.start is None or token.end is None:
                    continue
                token_word = (token.word or "").strip()
                if not token_word:
                    continue
                words.append(WordTimestamp(start=float(token.start), end=float(token.end), word=token_word))

        full_text = " ".join(transcript_chunks).strip()
        if not full_text:
            raise RuntimeError("Transcription returned empty text")

        return full_text, words

    def _analyze_viral_moments(
        self,
        transcript_text: str,
        video_duration: float,
        clips_count: int,
        default_clip_duration: int,
    ) -> list[dict]:
        """
        Ask OpenRouter model to pick viral moments and return strict JSON array.

        If the API call fails or responds with invalid JSON, fallback heuristics are used
        so rendering can still proceed in production.
        """
        publish_progress(self.video.id, "ai_analysis", 52, "Analyzing transcript for viral moments")
        settings_row = self.db.scalar(select(SystemSettings).where(SystemSettings.id == 1))
        if not settings_row or not settings_row.openrouter_api_key:
            return self._fallback_moments(video_duration, clips_count, default_clip_duration)

        prompt = (
            "You are a viral short-form content creator. "
            "Given a full transcript, select the best moments for short clips. "
            "Return ONLY a JSON array with exactly "
            f"{clips_count} objects using this schema: "
            '{"start": number, "end": number, "reason": string, "title": string, "description": string, "hashtags": string[]}. '
            f"Each clip should be about {default_clip_duration} seconds and must fit within video duration {video_duration:.2f}. "
            "No markdown, no extra text."
        )

        payload = {
            "model": settings_row.openrouter_model,
            "messages": [
                {"role": "system", "content": prompt},
                {"role": "user", "content": transcript_text},
            ],
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
        }
        headers = {
            "Authorization": f"Bearer {settings_row.openrouter_api_key}",
            "Content-Type": "application/json",
        }

        try:
            response = requests.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers=headers,
                json=payload,
                timeout=120,
            )
            response.raise_for_status()
            data = response.json()
            content = data["choices"][0]["message"]["content"]
            moments = self._parse_moments_response(content)
            normalized = self._normalize_moments(moments, video_duration, clips_count, default_clip_duration)
            if normalized:
                return normalized
        except Exception:
            pass

        return self._fallback_moments(video_duration, clips_count, default_clip_duration)

    def _parse_moments_response(self, content: str) -> list[dict]:
        """Parse array JSON or JSON object containing an items/moments array."""
        cleaned = content.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.replace("```json", "").replace("```", "").strip()

        parsed = json.loads(cleaned)
        if isinstance(parsed, list):
            return parsed
        if isinstance(parsed, dict):
            if isinstance(parsed.get("moments"), list):
                return parsed["moments"]
            if isinstance(parsed.get("items"), list):
                return parsed["items"]
        raise ValueError("Unsupported OpenRouter JSON structure")

    def _normalize_moments(
        self,
        raw_moments: list[dict],
        video_duration: float,
        clips_count: int,
        default_clip_duration: int,
    ) -> list[dict]:
        """Validate, clamp, and normalize model output into render-safe clip windows."""
        normalized: list[dict] = []
        for item in raw_moments:
            try:
                start = max(0.0, float(item.get("start", 0.0)))
                end = float(item.get("end", start + default_clip_duration))
            except (TypeError, ValueError):
                continue

            if end <= start:
                end = start + default_clip_duration
            if end > video_duration:
                overflow = end - video_duration
                end = video_duration
                start = max(0.0, start - overflow)
            if end - start < 3.0:
                continue

            hashtags_raw = item.get("hashtags", [])
            hashtags: list[str]
            if isinstance(hashtags_raw, list):
                hashtags = [str(tag).strip() for tag in hashtags_raw if str(tag).strip()]
            elif isinstance(hashtags_raw, str):
                hashtags = [tag.strip() for tag in hashtags_raw.split() if tag.strip()]
            else:
                hashtags = []

            normalized.append(
                {
                    "start": start,
                    "end": end,
                    "reason": str(item.get("reason", "")),
                    "title": str(item.get("title", "")) or f"Clip {len(normalized) + 1}",
                    "description": str(item.get("description", "")),
                    "hashtags": hashtags,
                }
            )

            if len(normalized) >= clips_count:
                break

        if len(normalized) < clips_count:
            fallback = self._fallback_moments(video_duration, clips_count, default_clip_duration)
            while len(normalized) < clips_count and fallback:
                normalized.append(fallback[len(normalized)])

        return normalized[:clips_count]

    def _fallback_moments(self, video_duration: float, clips_count: int, default_clip_duration: int) -> list[dict]:
        """Safe fallback that evenly distributes clips across the source duration."""
        clips_count = max(1, clips_count)
        clip_len = max(5, default_clip_duration)
        available = max(video_duration - clip_len, 0.0)
        step = available / max(clips_count, 1)

        moments: list[dict] = []
        for idx in range(clips_count):
            start = min(step * idx, max(video_duration - clip_len, 0.0))
            end = min(start + clip_len, video_duration)
            moments.append(
                {
                    "start": start,
                    "end": end,
                    "reason": "Fallback moment",
                    "title": f"Clip {idx + 1}",
                    "description": "Auto-selected fallback clip",
                    "hashtags": ["#clipforge", "#shorts"],
                }
            )
        return moments

    def _estimate_face_center_x(self, video_path: Path, start_seconds: float, end_seconds: float) -> int:
        """
        Estimate subject center using sparse face sampling (~10 frames).

        This deliberately avoids per-frame processing to keep CPU load low.
        """
        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            raise RuntimeError("Unable to read video for face tracking")

        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        if width <= 0:
            cap.release()
            raise RuntimeError("Invalid source width for face tracking")

        sample_count = 10
        span = max(end_seconds - start_seconds, 0.01)
        sample_times = [start_seconds + (span * i / max(sample_count - 1, 1)) for i in range(sample_count)]

        center_candidates: list[int] = []
        with mp.solutions.face_detection.FaceDetection(model_selection=0, min_detection_confidence=0.5) as detector:
            for ts in sample_times:
                cap.set(cv2.CAP_PROP_POS_MSEC, ts * 1000.0)
                ok, frame = cap.read()
                if not ok or frame is None:
                    continue

                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                result = detector.process(rgb)
                if not result.detections:
                    continue

                # Choose the largest face candidate for robustness.
                best_center = None
                best_area = 0.0
                for det in result.detections:
                    bbox = det.location_data.relative_bounding_box
                    area = float(bbox.width * bbox.height)
                    if area <= best_area:
                        continue
                    cx = int((bbox.xmin + (bbox.width / 2.0)) * width)
                    best_center = cx
                    best_area = area

                if best_center is not None:
                    center_candidates.append(best_center)

        cap.release()

        if not center_candidates:
            return width // 2
        return int(sum(center_candidates) / len(center_candidates))

    def _build_ass_subtitles(
        self,
        words: list[WordTimestamp],
        clip_start: float,
        clip_end: float,
        clip_id: int,
    ) -> Path:
        """
        Build an ASS subtitle track using word-level timestamps.

        We keep 3-4 words per subtitle event for short-form readability.
        """
        subtitle_cfg = self.video.subtitle_config or {}
        font_name = str(subtitle_cfg.get("font", "Arial"))
        font_size = int(subtitle_cfg.get("size", 56))
        hex_color = str(subtitle_cfg.get("color", "#FFFFFF"))
        ass_color = self._hex_to_ass_color(hex_color)

        clip_words = [w for w in words if w.start >= clip_start and w.end <= clip_end]
        # If precise range matching yields nothing, use overlap matching as fallback.
        if not clip_words:
            clip_words = [w for w in words if w.end >= clip_start and w.start <= clip_end]

        shifted: list[WordTimestamp] = []
        for token in clip_words:
            shifted.append(
                WordTimestamp(
                    start=max(0.0, token.start - clip_start),
                    end=max(0.05, token.end - clip_start),
                    word=token.word,
                )
            )

        ass_lines = [
            "[Script Info]",
            "ScriptType: v4.00+",
            "WrapStyle: 2",
            "ScaledBorderAndShadow: yes",
            "YCbCr Matrix: TV.601",
            "",
            "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour,"
            " Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow,"
            " Alignment, MarginL, MarginR, MarginV, Encoding",
            f"Style: Default,{font_name},{font_size},{ass_color},&H000000FF,&H00101010,&H5A000000,"
            "0,0,0,0,100,100,0,0,1,2,1,2,80,80,90,1",
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        ]

        # Group words in 3-4 chunks by alternating group size to keep pacing dynamic.
        idx = 0
        group_size_switch = [3, 4]
        switch_index = 0
        while idx < len(shifted):
            size = group_size_switch[switch_index % len(group_size_switch)]
            group = shifted[idx : idx + size]
            if not group:
                break

            start_ts = group[0].start
            end_ts = max(group[-1].end, start_ts + 0.2)
            text = " ".join(token.word for token in group)
            ass_lines.append(
                f"Dialogue: 0,{self._ass_time(start_ts)},{self._ass_time(end_ts)},Default,,0,0,0,,{text}"
            )

            idx += size
            switch_index += 1

        subtitle_path = self._subs_dir / f"clip_{clip_id}.ass"
        subtitle_path.write_text("\n".join(ass_lines), encoding="utf-8")
        return subtitle_path

    def _render_clip(
        self,
        video_path: Path,
        clip_id: int,
        clip_start: float,
        clip_end: float,
        face_center_x: int,
        subtitle_file: Path,
    ) -> Path:
        """
        Render final clip using FFmpeg.

        Required constraints:
        - threads capped to 2
        - superfast preset
        - metadata removed
        - 9:16 framing with face-aware crop center
        """
        duration = max(clip_end - clip_start, 0.2)
        src_w, src_h = self._get_video_dimensions(video_path)

        target_ratio = 9.0 / 16.0
        src_ratio = src_w / max(src_h, 1)

        if src_ratio >= target_ratio:
            crop_w = int(src_h * target_ratio)
            crop_h = src_h
        else:
            crop_w = src_w
            crop_h = int(src_w / target_ratio)
            if crop_h > src_h:
                crop_h = src_h

        crop_x = max(0, min(int(face_center_x - (crop_w / 2)), max(src_w - crop_w, 0)))
        crop_y = max(0, int((src_h - crop_h) / 2))

        uniq_cfg = self.video.uniquization_settings or {}
        enable_noise = bool(uniq_cfg.get("noise", False))
        enable_micro_zoom = bool(uniq_cfg.get("micro_zoom", False))

        filters: list[str] = [
            f"crop={crop_w}:{crop_h}:{crop_x}:{crop_y}",
            "scale=1080:1920",
        ]
        if enable_noise:
            filters.append("noise=alls=6:allf=t+u")
        if enable_micro_zoom:
            filters.extend(["scale=1102:1958", "crop=1080:1920"])

        ass_safe = str(subtitle_file).replace("\\", "\\\\").replace(":", "\\:")
        filters.append(f"ass={ass_safe}")

        output_path = self._clips_dir / f"clip_{clip_id}_{uuid4().hex[:8]}.mp4"
        command = [
            "ffmpeg",
            "-y",
            "-ss",
            f"{clip_start:.3f}",
            "-t",
            f"{duration:.3f}",
            "-i",
            str(video_path),
            "-vf",
            ",".join(filters),
            "-map_metadata",
            "-1",
            "-c:v",
            "libx264",
            "-preset",
            "superfast",
            "-threads",
            "2",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            str(output_path),
        ]

        result = subprocess.run(command, capture_output=True, text=True, check=False)
        if result.returncode != 0:
            raise RuntimeError(f"FFmpeg failed: {result.stderr.strip() or result.stdout.strip()}")

        return output_path

    def _get_video_duration_seconds(self, video_path: Path) -> float:
        """Get source duration with ffprobe for reliable clip boundary normalization."""
        command = [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(video_path),
        ]
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        if result.returncode != 0:
            raise RuntimeError(f"ffprobe failed: {result.stderr.strip() or result.stdout.strip()}")
        try:
            duration = float(result.stdout.strip())
        except ValueError as exc:
            raise RuntimeError("Unable to parse video duration from ffprobe") from exc
        return max(duration, 0.0)

    def _get_video_dimensions(self, video_path: Path) -> tuple[int, int]:
        """Read source dimensions once per clip render for crop math."""
        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            raise RuntimeError("Unable to open video while reading dimensions")
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        cap.release()
        if width <= 0 or height <= 0:
            raise RuntimeError("Invalid source dimensions")
        return width, height

    def _hex_to_ass_color(self, hex_color: str) -> str:
        """Convert #RRGGBB into ASS BGR format (&H00BBGGRR)."""
        value = hex_color.strip().lstrip("#")
        if len(value) != 6:
            value = "FFFFFF"
        try:
            r = int(value[0:2], 16)
            g = int(value[2:4], 16)
            b = int(value[4:6], 16)
        except ValueError:
            r, g, b = 255, 255, 255
        return f"&H00{b:02X}{g:02X}{r:02X}"

    def _ass_time(self, seconds: float) -> str:
        """Format seconds to ASS timestamp H:MM:SS.CS."""
        total = max(seconds, 0.0)
        hours = int(total // 3600)
        minutes = int((total % 3600) // 60)
        secs = int(total % 60)
        centis = int(round((total - int(total)) * 100))
        if centis >= 100:
            centis = 99
        return f"{hours}:{minutes:02d}:{secs:02d}.{centis:02d}"
