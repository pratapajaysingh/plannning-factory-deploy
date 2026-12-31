"""Keep machine time and provider usage independent of graph rollbacks."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    for field in ("machine_ms", "model_attempts", "reported_tokens", "metered_responses"):
        op.add_column("runs", sa.Column(field, sa.BigInteger(), nullable=False, server_default="0"))
