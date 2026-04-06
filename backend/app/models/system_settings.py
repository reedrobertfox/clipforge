from sqlalchemy import CheckConstraint, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin


class SystemSettings(TimestampMixin, Base):
    """
    Global singleton configuration table.

    This table is intentionally constrained to one row where id=1.
    """

    __tablename__ = "system_settings"
    __table_args__ = (
        CheckConstraint("id = 1", name="ck_system_settings_singleton_id_is_one"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    openrouter_api_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    openrouter_model: Mapped[str] = mapped_column(String(255), nullable=False, default="openai/gpt-4o-mini")
