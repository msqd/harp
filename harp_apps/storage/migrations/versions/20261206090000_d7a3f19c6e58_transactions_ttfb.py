"""record the time to first byte of transactions

Adds a nullable ``transactions.ttfb`` float column holding the milliseconds from the request start to the first
response byte sent to the client. Existing rows get ``NULL``: their time to first byte was not recorded.

SQLite never reaches this migration: ``harp_apps/storage/utils/migrations.py`` takes a
``Base.metadata.create_all`` branch for that dialect.

Revision ID: d7a3f19c6e58
Revises: c5e8b2d41f73
Create Date: 2026-12-06 09:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d7a3f19c6e58"
down_revision: Union[str, None] = "c5e8b2d41f73"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("transactions", sa.Column("ttfb", sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column("transactions", "ttfb")
