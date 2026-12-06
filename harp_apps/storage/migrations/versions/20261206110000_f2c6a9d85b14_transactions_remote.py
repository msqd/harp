"""record the remote that served each transaction

Adds a nullable, indexed ``transactions.x_remote`` column holding the base URL of the remote that served the
transaction, without credentials or query string. Existing rows get ``NULL``: their remote was not recorded.

SQLite never reaches this migration: ``harp_apps/storage/utils/migrations.py`` takes a
``Base.metadata.create_all`` branch for that dialect.

Revision ID: f2c6a9d85b14
Revises: e4b8a60d3f19
Create Date: 2026-12-06 11:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f2c6a9d85b14"
down_revision: Union[str, None] = "e4b8a60d3f19"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("transactions", sa.Column("x_remote", sa.String(length=2048), nullable=True))
    op.create_index(op.f("ix_transactions_x_remote"), "transactions", ["x_remote"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_transactions_x_remote"), table_name="transactions")
    op.drop_column("transactions", "x_remote")
