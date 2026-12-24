"""Frozen v1 schema, including adoption of pre-Alembic installations."""
from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None


def upgrade(schema=None):
    meta = sa.MetaData(schema=schema)
    def key(name="id", length=None):
        return sa.Column(name, sa.String(length), primary_key=True)

    def field(name, kind=sa.String, **options):
        return sa.Column(name, kind, nullable=False, **options)

    def owner(primary=False, index=False):
        return sa.Column("owner", sa.String, sa.ForeignKey("accounts.id"), nullable=False,
                         primary_key=primary, index=index)

    sa.Table("accounts", meta, key(), sa.Column("subject", sa.String, unique=True),
             field("profile", sa.JSON), field("cart", sa.JSON), sa.Column("preview", sa.JSON))
    sa.Table("restaurants", meta, key(), field("city", index=True), field("data", sa.JSON))
    sa.Table("dishes", meta, key(), sa.Column("restaurant_id", sa.String, sa.ForeignKey("restaurants.id"),
             nullable=False, index=True), field("data", sa.JSON))
    sa.Table("conversations", meta, owner(primary=True), field("messages", sa.JSON),
             field("rules", sa.JSON), sa.Column("order_budget", sa.Integer))
    sa.Table("group_links", meta, owner(primary=True), field("digest", sa.String(64), unique=True),
             field("restaurant"), field("expires", sa.Integer), field("rules", sa.JSON))
    sa.Table("orders", meta, key(), owner(index=True), field("snapshot", sa.JSON),
             field("placed", sa.Integer), field("cancelled", sa.Boolean))
    sa.Table("tokens", meta, key("digest",64), owner(), field("expires", sa.Integer))

    connection = op.get_bind()
    inspector = sa.inspect(connection)
    for table in meta.sorted_tables:
        if not inspector.has_table(table.name, schema=schema):
            continue
        columns = {c["name"] for c in inspector.get_columns(table.name, schema=schema)}
        pk = inspector.get_pk_constraint(table.name, schema=schema)["constrained_columns"]
        if not set(table.columns.keys()) <= columns or pk != list(table.primary_key.columns.keys()):
            raise RuntimeError(f"Existing table {table.name} does not match the v1 baseline")
    meta.create_all(connection, checkfirst=True)


def downgrade(schema=None):
    raise RuntimeError("The baseline may contain existing user data. Restore a backup instead.")
