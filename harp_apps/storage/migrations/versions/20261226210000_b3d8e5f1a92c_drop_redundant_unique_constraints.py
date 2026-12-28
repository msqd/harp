"""drop redundant unique constraints

Every ``id`` primary key also had a ``UNIQUE`` constraint, and ``tag_values`` had the same one twice (``_tag_values_uc``
and ``__values_uc``). Each costs an index that every insert maintains and no query needs.

SQLite never reaches this migration: ``harp_apps/storage/utils/migrations.py`` takes a
``Base.metadata.create_all`` branch for that dialect.

Revision ID: b3d8e5f1a92c
Revises: f2c9d84a7b10
Create Date: 2026-12-26 21:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b3d8e5f1a92c"
down_revision: Union[str, None] = "f2c9d84a7b10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLES = ("blobs", "messages", "metrics", "tag_values", "tags", "trans_user_flags", "transactions", "users")


def upgrade() -> None:
    for table in TABLES:
        constraint = f"{table}_id_key"
        # A foreign key depends on one unique index of the table it references. It is the primary key, except in a
        # database restored from a dump: there it is this constraint, which PostgreSQL then refuses to drop.
        foreign_keys = _foreign_keys_using(constraint)
        for source, name, _ in foreign_keys:
            op.execute(f"ALTER TABLE {source} DROP CONSTRAINT {name}")
        op.drop_constraint(constraint, table, type_="unique")
        for source, name, definition in foreign_keys:
            op.execute(f"ALTER TABLE {source} ADD CONSTRAINT {name} {definition}")
    op.drop_constraint("_tag_values_uc", "tag_values", type_="unique")


def _foreign_keys_using(index: str) -> Sequence[sa.Row]:
    query = sa.text(
        "SELECT conrelid::regclass::text, quote_ident(conname), pg_get_constraintdef(oid) "
        "FROM pg_constraint WHERE contype = 'f' AND conindid = to_regclass(:index)"
    )
    return op.get_bind().execute(query, {"index": index}).all()


def downgrade() -> None:
    op.create_unique_constraint("_tag_values_uc", "tag_values", ["tag_id", "value"])
    for table in TABLES:
        op.create_unique_constraint(f"{table}_id_key", table, ["id"])
