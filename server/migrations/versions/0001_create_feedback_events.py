"""Create the privacy-minimal anonymous feedback table."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_feedback_events"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "feedback_events",
        sa.Column("event_id", sa.String(length=36), primary_key=True),
        sa.Column("event_nonce", sa.String(length=128), nullable=False),
        sa.Column("model_version", sa.String(length=64), nullable=False),
        sa.Column("species", sa.String(length=32), nullable=False),
        sa.Column("caught", sa.Boolean(), nullable=False),
        sa.Column("prediction_score", sa.Float(), nullable=False),
        sa.Column("time_bucket", sa.String(length=32), nullable=False),
        sa.Column("water_type", sa.String(length=32), nullable=False),
        sa.Column("coarse_region", sa.String(length=16), nullable=True),
        sa.Column("effort_bucket", sa.String(length=32), nullable=True),
        sa.Column("environmental_features", sa.JSON(), nullable=False),
        sa.Column(
            "accepted_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("event_nonce", name="uq_feedback_events_event_nonce"),
    )


def downgrade() -> None:
    op.drop_table("feedback_events")
