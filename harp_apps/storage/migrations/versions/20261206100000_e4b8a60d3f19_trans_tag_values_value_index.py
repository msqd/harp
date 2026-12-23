"""index trans_tag_values by value

Adds a ``(value_id, transaction_id)`` index on ``trans_tag_values``. The primary key is ordered
``(transaction_id, value_id)``, so looking transactions up by tag value walked the whole key.

SQLite never reaches this migration: ``harp_apps/storage/utils/migrations.py`` takes a
``Base.metadata.create_all`` branch for that dialect.

Revision ID: e4b8a60d3f19
Revises: d7a3f19c6e58
Create Date: 2026-12-06 10:00:00.000000

"""

from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e4b8a60d3f19"
down_revision: Union[str, None] = "d7a3f19c6e58"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index("ix_trans_tag_values_value_id_transaction_id", "trans_tag_values", ["value_id", "transaction_id"])


def downgrade() -> None:
    op.drop_index("ix_trans_tag_values_value_id_transaction_id", table_name="trans_tag_values")
