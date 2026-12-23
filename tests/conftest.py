"""Tests use a real PostgreSQL test database, the same kind as production, not a stand-in."""

import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

from playcards.db import Base, make_sessionmaker

SERVER = os.environ.get("TEST_DATABASE_SERVER",
                        "postgresql+psycopg://playcards:playcards-local-only@localhost:5442")


@pytest.fixture(scope="session")
def database_url():
    try:
        admin = create_engine(f"{SERVER}/playcards", isolation_level="AUTOCOMMIT")
        with admin.connect() as connection:
            exists = connection.scalar(text("select 1 from pg_database where datname = 'playcards_test'"))
            if not exists:
                connection.execute(text("create database playcards_test"))
    except OperationalError:
        pytest.skip("Database not running. Start it with: docker compose up -d")
    return f"{SERVER}/playcards_test"


@pytest.fixture
def sessions(database_url):
    sessions = make_sessionmaker(database_url)
    engine = sessions.kw["bind"]
    Base.metadata.drop_all(engine)  # Every test starts with empty tables
    Base.metadata.create_all(engine)
    return sessions
