"""v6 invitation optional shared passcode columns

Revision ID: a8c4e190b3d2
Revises: f7a2c109d4b8
Create Date: 2026-12-12 12:55:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a8c4e190b3d2"
down_revision: Union[str, Sequence[str], None] = "f7a2c109d4b8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("invitations", sa.Column("passcode_hash", sa.String(length=128), nullable=True))
    op.add_column("invitations", sa.Column("passcode_attempts", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("invitations", "passcode_attempts")
    op.drop_column("invitations", "passcode_hash")
