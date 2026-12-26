"""merge order idempotency and billing heads

Revision ID: 645437784eb5
Revises: 88e1f2a3b4c5, f0a1b2c3d4e5
Create Date: 2026-12-26 14:36:21.024586

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '645437784eb5'
down_revision: Union[str, Sequence[str], None] = ('88e1f2a3b4c5', 'f0a1b2c3d4e5')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
