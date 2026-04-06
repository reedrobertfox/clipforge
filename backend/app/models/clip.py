from typing import TYPE_CHECKING

from sqlalchemy import Enum, ForeignKey, Float, String, Text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import JobStatus
from app.models.mixins import TimestampMixin

if TYPE_CHECKING:
    from app.models.video import Video


class Clip(TimestampMixin, Base):
    """Represents one AI-selected short clip rendered from a source video."""

    __tablename__ = "clips"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    video_id: Mapped[int] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), index=True, nullable=False)

    file_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    status: Mapped[JobStatus] = mapped_column(
        Enum(JobStatus, name="clip_status_enum"), default=JobStatus.PENDING, nullable=False
    )

    # AI-generated metadata fields for social publishing.
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    hashtags: Mapped[list[str]] = mapped_column(ARRAY(String(64)), nullable=False, default=list)

    start_time: Mapped[float] = mapped_column(Float, nullable=False)
    end_time: Mapped[float] = mapped_column(Float, nullable=False)
    format: Mapped[str] = mapped_column(String(16), nullable=False, default="9:16")

    video: Mapped["Video"] = relationship(back_populates="clips")
