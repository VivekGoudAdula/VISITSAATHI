from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo

from app.db.store import DEFAULT_DSN, DEFAULT_MONGO, Store
from app.main import create_app


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """The suite must never send test data to live services."""
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    monkeypatch.setenv("LIVE_CALLS_ENABLED", "false")
    monkeypatch.setenv("LANGSMITH_TRACING", "false")


@pytest.fixture
def api():
    """Give each scenario fresh visits and leave the operator's data untouched."""
    name = "test_" + uuid4().hex
    schema = sql.Identifier(name)
    dsn = make_conninfo(DEFAULT_DSN, options=f"-c search_path={name}")
    store = Store(dsn, DEFAULT_MONGO.rsplit("/", 1)[0] + "/" + name)
    with psycopg.connect(DEFAULT_DSN, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
        try:
            with TestClient(create_app(store)) as client:
                try:
                    yield client, store
                finally:
                    store.mongo.drop_database(name)
        finally:
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))
