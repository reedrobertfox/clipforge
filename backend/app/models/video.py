from typing import TYPE_CHECKING, Any

from sqlalchemy import Enum, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import JobStatus, SourceType
from app.models.mixins import TimestampMixin

if TYPE_CHECKING:
    from app.models.clip import Clip
    from app.models.user import User


class Video(TimestampMixin, Base):
    """Represents an uploaded or remote source video and its generation state."""

    __tablename__ = "videos"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)

    source_type: Mapped[SourceType] = mapped_column(Enum(SourceType, name="source_type_enum"), nullable=False)
    local_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)

    status: Mapped[JobStatus] = mapped_column(
        Enum(JobStatus, name="video_status_enum"), default=JobStatus.PENDING, nullable=False
    )
    progress: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # Store generation knobs as JSON for flexibility and future-proofing.
    generation_settings: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    subtitle_config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    uniquization_settings: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    user: Mapped["User"] = relationship(back_populates="videos")
    clips: Mapped[list["Clip"]] = relationship(back_populates="video", cascade="all, delete-orphan")
