import os
from uuid import uuid4

import pytest
from sqlalchemy import inspect, select, func
from sqlalchemy.schema import CreateSchema, DropSchema

from twiggy.db import Account, Base, Dish, Restaurant, database, initialize, migrate, transaction


def verify(engine):
    initialize(engine)
    with transaction(engine) as session:
        session.add(Account(id="existing",profile={"city":"Delhi"},cart={"D0001":1}))
    initialize(engine)
    schema = engine.get_execution_options().get("schema_translate_map",{}).get(None)
    with transaction(engine) as session:
        assert session.get(Account,"existing").cart == {"D0001":1}
        assert session.scalar(select(func.count()).select_from(Restaurant)) == 120
        assert session.scalar(select(func.count()).select_from(Dish)) == 3000
        indices = inspect(session.connection()).get_indexes("tokens", schema=schema)
        assert any(i["name"] == "ix_tokens_expires" for i in indices)


def test_new_database(tmp_path):
    verify(database("sqlite:///"+(tmp_path/"fresh.db").as_posix()))


def test_adopt_existing_database(tmp_path):
    engine = database("sqlite:///"+(tmp_path/"old.db").as_posix())
    Base.metadata.create_all(engine)
    with transaction(engine) as session:
        session.add(Account(id="prior",profile={"city":"Pune"},cart={"D0003":2}))
    migrate(engine)
    with transaction(engine) as session:
        assert session.get(Account,"prior").cart == {"D0003":2}


@pytest.mark.skipif(not os.getenv("TEST_POSTGRES_URL"),reason="requires test PostgreSQL")
def test_postgres():
    schema = "test_twiggy_"+uuid4().hex
    engine = database(os.environ["TEST_POSTGRES_URL"]).execution_options(schema_translate_map={None:schema})
    with engine.begin() as connection:
        connection.execute(CreateSchema(schema))
    try:
        verify(engine)
    finally:
        with engine.begin() as connection:
            connection.execute(DropSchema(schema,cascade=True))
        engine.dispose()
