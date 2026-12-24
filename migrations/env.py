"""Run online with the direct Neon connection or an explicitly supplied connection."""
from alembic import context
from sqlalchemy.schema import CreateSchema

from twiggy.db import Settings, database


def run(connection):
    schema = connection.get_execution_options().get("schema_translate_map", {}).get(None)
    if schema:
        connection.execute(CreateSchema(schema, if_not_exists=True))
    context.configure(connection=connection, version_table_schema=schema)
    with context.begin_transaction():
        context.run_migrations(schema=schema)


if context.is_offline_mode():
    raise RuntimeError("The baseline requires an online schema check.")
connection = context.config.attributes.get("connection")
if connection is not None:
    run(connection)
else:
    settings = Settings()
    url = settings.database_url_unpooled or settings.database_url
    if settings.production and not url.startswith(("postgresql://","postgresql+psycopg://")):
        raise ValueError("Production migrations require PostgreSQL")
    engine = database(url)
    try:
        with engine.begin() as connection:
            run(connection)
    finally:
        engine.dispose()
