"""widen messages.kind

``forwarded-request`` (17 characters) does not fit the former ``String(10)``.

SQLite never reaches this migration: ``harp_apps/storage/utils/migrations.py`` takes a
``Base.metadata.create_all`` branch for that dialect.

Revision ID: f2c9d84a7b10
Revises: f2c6a9d85b14
Create Date: 2026-12-06 11:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f2c9d84a7b10"
down_revision: Union[str, None] = "f2c6a9d85b14"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column("messages", "kind", existing_type=sa.String(10), type_=sa.String(20))


def downgrade() -> None:
    # Rows of a longer kind would not fit: they only exist from this revision on.
    op.execute("DELETE FROM messages WHERE length(kind) > 10")
    op.alter_column("messages", "kind", existing_type=sa.String(20), type_=sa.String(10))
