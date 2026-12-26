"""add public order idempotency keys

Revision ID: 88e1f2a3b4c5
Revises: 87d0e1f2a3b4
"""

from alembic import op
import sqlalchemy as sa


revision = "88e1f2a3b4c5"
down_revision = "87d0e1f2a3b4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("customer_orders", sa.Column("idempotency_key", sa.String(length=100), nullable=True))
    op.create_unique_constraint(
        "uq_customer_orders_shop_idempotency_key",
        "customer_orders",
        ["shop_id", "idempotency_key"],
    )


def downgrade() -> None:
    op.drop_constraint("uq_customer_orders_shop_idempotency_key", "customer_orders", type_="unique")
    op.drop_column("customer_orders", "idempotency_key")
