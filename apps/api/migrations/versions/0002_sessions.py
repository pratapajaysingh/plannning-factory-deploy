"""Isolate projects and retain job input until the first durable checkpoint."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    op.add_column("projects", sa.Column("owner", sa.String(64), nullable=True))
    op.create_index("ix_projects_owner", "projects", ["owner"])
    op.add_column("runs", sa.Column("initial_state", sa.JSON(), nullable=True))
    op.add_column("gates", sa.Column("grant_token", sa.String(64), nullable=True))
    op.create_index("ix_gate_grant", "gates", ["grant_token"], unique=True)
