"""ORM models (spec/data.md). Schema changes ship with an Alembic revision."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    MetaData,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class UtcDateTime(TypeDecorator[datetime]):
    """Stores naive UTC; always returns timezone-aware UTC datetimes."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: object) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is not None:
            value = value.astimezone(UTC)
        return value.replace(tzinfo=None)

    def process_result_value(self, value: datetime | None, dialect: object) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class Animation(Base):
    __tablename__ = "animations"
    __table_args__ = (
        CheckConstraint("current_version >= 1", name="current_version_positive"),
        CheckConstraint(
            "technique IN ('css', 'canvas', 'svg', 'threejs')", name="technique"
        ),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    source_variation_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(60), nullable=False)
    prompt: Mapped[str] = mapped_column(String(500), nullable=False)
    technique: Mapped[str] = mapped_column(String(16), nullable=False)
    style_direction: Mapped[str] = mapped_column(String(200), nullable=False)
    storyboard_json: Mapped[str] = mapped_column(Text, nullable=False)
    current_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)

    versions: Mapped[list[AnimationVersion]] = relationship(
        back_populates="animation",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="AnimationVersion.number",
    )


class AnimationVersion(Base):
    __tablename__ = "animation_versions"
    __table_args__ = (
        UniqueConstraint("animation_id", "number", name="uq_animation_versions_animation_number"),
        CheckConstraint("number >= 1", name="number_positive"),
        CheckConstraint("attempts >= 1", name="attempts_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    animation_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("animations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    based_on: Mapped[int | None] = mapped_column(Integer, nullable=True)
    instruction: Mapped[str | None] = mapped_column(String(500), nullable=True)
    html: Mapped[str] = mapped_column(Text, nullable=False)
    render_ok: Mapped[bool] = mapped_column(Boolean, nullable=False)
    render_report_json: Mapped[str] = mapped_column(Text, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)

    animation: Mapped[Animation] = relationship(back_populates="versions")
