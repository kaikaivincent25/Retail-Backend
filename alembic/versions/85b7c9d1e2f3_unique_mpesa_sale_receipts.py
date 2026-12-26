"""prevent reuse of M-Pesa receipts on sales

Revision ID: 85b7c9d1e2f3
Revises: 84a3798b914e
"""

from alembic import op


revision = "85b7c9d1e2f3"
down_revision = "84a3798b914e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_sales_mpesa_receipt_number",
        "sales",
        ["mpesa_receipt_number"],
    )


def downgrade() -> None:
    op.drop_constraint("uq_sales_mpesa_receipt_number", "sales", type_="unique")
