"""add six-month billing and unify paid plan access

Revision ID: f0a1b2c3d4e5
Revises: e9c2a7f4b601
"""

from alembic import op
import sqlalchemy as sa


revision = "f0a1b2c3d4e5"
down_revision = "e9c2a7f4b601"
branch_labels = None
depends_on = None


PAID_FEATURES = (
    "inventory.reports",
    "reports.basic",
    "reports.full",
    "reports.export",
    "scheduled.reports",
    "multi_branch",
    "audit.logs",
    "expenses",
    "online_store",
)


def upgrade() -> None:
    op.add_column("billing_plans", sa.Column("six_month_price", sa.Integer(), nullable=True))
    op.add_column(
        "subscriptions",
        sa.Column("billing_cycle", sa.String(length=10), nullable=False, server_default="monthly"),
    )

    connection = op.get_bind()
    plans = sa.table(
        "billing_plans",
        sa.column("id", sa.Integer()),
        sa.column("code", sa.String()),
        sa.column("monthly_price", sa.Integer()),
        sa.column("six_month_price", sa.Integer()),
        sa.column("features", sa.JSON()),
        sa.column("is_active", sa.Boolean()),
    )
    for row in connection.execute(
        sa.select(plans.c.id, plans.c.code, plans.c.monthly_price, plans.c.features)
    ).mappings():
        is_free = row["code"] == "free"
        features = dict(row["features"] or {})
        if not is_free:
            features.update({feature: True for feature in PAID_FEATURES})
        connection.execute(
            plans.update()
            .where(plans.c.id == row["id"])
            .values(
                six_month_price=0 if is_free else row["monthly_price"] * 6,
                features=features,
                is_active=is_free or row["code"] == "business",
            )
        )

    connection.execute(sa.text("""
        UPDATE subscriptions
        SET billing_cycle = COALESCE(
            (
                SELECT billing_payments.billing_cycle
                FROM billing_payments
                WHERE billing_payments.shop_id = subscriptions.shop_id
                  AND billing_payments.status = 'completed'
                ORDER BY billing_payments.created_at DESC
                LIMIT 1
            ),
            'monthly'
        )
    """))


def downgrade() -> None:
    op.drop_column("subscriptions", "billing_cycle")
    op.drop_column("billing_plans", "six_month_price")
