"""prevent reuse of M-Pesa receipts on billing payments

Revision ID: 87d0e1f2a3b4
Revises: 86c9d0e1f2a3
"""

from alembic import op


revision = "87d0e1f2a3b4"
down_revision = "86c9d0e1f2a3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_billing_payments_receipt_number",
        "billing_payments",
        ["receipt_number"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_billing_payments_receipt_number",
        "billing_payments",
        type_="unique",
    )
