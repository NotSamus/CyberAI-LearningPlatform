"""due dates for teachers' lessons

Revision ID: f924b740268c
Revises: ff7bb59edf42
Create Date: 2026-12-28 10:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f924b740268c'
down_revision: Union[str, Sequence[str], None] = 'ff7bb59edf42'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Lessons have no due date until a teacher gives one."""
    op.add_column('lessons', sa.Column('due_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column('lessons', 'due_at')
