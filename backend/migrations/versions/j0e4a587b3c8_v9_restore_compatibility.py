"""v9 compatibility bridge preserving existing tables and invitation passcode columns

Revision ID: j0e4a587b3c8
Revises: i9d3f476a2b7
Create Date: 2026-12-12 14:33:00.000000
"""

from typing import Sequence, Union

from alembic import context, op
import sqlalchemy as sa


revision: str = "j0e4a587b3c8"
down_revision: Union[str, Sequence[str], None] = "i9d3f476a2b7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Existing production Neon DB may already be stamped at i9d3f476a2b7.
    # Verify required V9 invitation passcode columns exist without modifying or deleting any existing tables.
    if context.is_offline_mode():
        return
    inspector = sa.inspect(op.get_bind())
    if "invitations" in inspector.get_table_names():
        cols = {c["name"] for c in inspector.get_columns("invitations")}
        if "passcode_hash" not in cols:
            op.add_column("invitations", sa.Column("passcode_hash", sa.String(length=128), nullable=True))
        if "passcode_attempts" not in cols:
            op.add_column("invitations", sa.Column("passcode_attempts", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    # Non-destructive: do not drop production columns or tables on downgrade.
    pass
