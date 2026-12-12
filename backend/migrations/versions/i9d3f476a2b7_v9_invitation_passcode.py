"""v9 invitation optional shared passcode columns

Revision ID: i9d3f476a2b7
Revises: h8c2e365f1a6
Create Date: 2026-12-12 14:25:00.000000
"""

from typing import Sequence, Union

from alembic import context, op
import sqlalchemy as sa


revision: str = "i9d3f476a2b7"
down_revision: Union[str, Sequence[str], None] = "h8c2e365f1a6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    existing_cols: set[str] = set()
    if not context.is_offline_mode():
        inspector = sa.inspect(op.get_bind())
        if "invitations" in inspector.get_table_names():
            existing_cols = {c["name"] for c in inspector.get_columns("invitations")}

    if "passcode_hash" not in existing_cols:
        op.add_column("invitations", sa.Column("passcode_hash", sa.String(length=128), nullable=True))
    if "passcode_attempts" not in existing_cols:
        op.add_column("invitations", sa.Column("passcode_attempts", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("invitations", "passcode_attempts")
    op.drop_column("invitations", "passcode_hash")
