"""add server-side auth token revocation versions

Revision ID: 86c9d0e1f2a3
Revises: 85b7c9d1e2f3
"""

from alembic import op
import sqlalchemy as sa


revision = "86c9d0e1f2a3"
down_revision = "85b7c9d1e2f3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("auth_token_version", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "platform_users",
        sa.Column("auth_token_version", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_column("platform_users", "auth_token_version")
    op.drop_column("users", "auth_token_version")
