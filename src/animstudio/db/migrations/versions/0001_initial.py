"""initial schema: animations, animation_versions

Revision ID: 0001
Revises:
Create Date: 2026-12-12

"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "animations",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("source_variation_id", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=60), nullable=False),
        sa.Column("prompt", sa.String(length=500), nullable=False),
        sa.Column("technique", sa.String(length=16), nullable=False),
        sa.Column("style_direction", sa.String(length=200), nullable=False),
        sa.Column("storyboard_json", sa.Text(), nullable=False),
        sa.Column("current_version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "current_version >= 1", name="ck_animations_current_version_positive"
        ),
        sa.CheckConstraint(
            "technique IN ('css', 'canvas', 'svg', 'threejs')", name="ck_animations_technique"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_animations"),
        sa.UniqueConstraint("source_variation_id", name="uq_animations_source_variation_id"),
    )
    op.create_table(
        "animation_versions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("animation_id", sa.String(length=32), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("based_on", sa.Integer(), nullable=True),
        sa.Column("instruction", sa.String(length=500), nullable=True),
        sa.Column("html", sa.Text(), nullable=False),
        sa.Column("render_ok", sa.Boolean(), nullable=False),
        sa.Column("render_report_json", sa.Text(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("number >= 1", name="ck_animation_versions_number_positive"),
        sa.CheckConstraint("attempts >= 1", name="ck_animation_versions_attempts_positive"),
        sa.ForeignKeyConstraint(
            ["animation_id"],
            ["animations.id"],
            name="fk_animation_versions_animation_id_animations",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_animation_versions"),
        sa.UniqueConstraint(
            "animation_id", "number", name="uq_animation_versions_animation_number"
        ),
    )
    op.create_index(
        "ix_animation_versions_animation_id", "animation_versions", ["animation_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_animation_versions_animation_id", table_name="animation_versions")
    op.drop_table("animation_versions")
    op.drop_table("animations")
