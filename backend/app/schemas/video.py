from typing import Any

from pydantic import BaseModel, Field, field_validator


class VideoGenerateForm(BaseModel):
    youtube_url: str | None = None
    generation_settings: dict[str, Any] = Field(default_factory=dict)
    subtitle_config: dict[str, Any] = Field(default_factory=dict)
    uniquization_settings: dict[str, Any] = Field(default_factory=dict)

    @field_validator("generation_settings")
    @classmethod
    def validate_generation_settings(cls, value: dict[str, Any]) -> dict[str, Any]:
        clips_count = int(value.get("clips_count", 1))
        if clips_count < 1 or clips_count > 20:
            raise ValueError("generation_settings.clips_count must be between 1 and 20")
        duration = int(value.get("duration", 30))
        if duration < 5 or duration > 180:
            raise ValueError("generation_settings.duration must be between 5 and 180 seconds")
        return value


class VideoCreateResponse(BaseModel):
    id: int
    status: str
    progress: int


class ProgressMessage(BaseModel):
    stage: str
    progress: int
    message: str
