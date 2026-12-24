"""Index expiration cleanup on token issuance."""
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade(schema=None):
    for table in ("tokens", "group_links"):
        op.create_index(f"ix_{table}_expires", table, ["expires"], schema=schema, if_not_exists=True)


def downgrade(schema=None):
    for table in ("tokens", "group_links"):
        op.drop_index(f"ix_{table}_expires", table_name=table, schema=schema)
