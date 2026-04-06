from pydantic import BaseModel, Field


class SystemSettingsUpdate(BaseModel):
    openrouter_api_key: str | None = Field(default=None, max_length=8192)
    openrouter_model: str = Field(default="openai/gpt-4o-mini", min_length=1, max_length=255)


class SystemSettingsOut(BaseModel):
    id: int
    openrouter_api_key: str | None
    openrouter_model: str

    model_config = {"from_attributes": True}
