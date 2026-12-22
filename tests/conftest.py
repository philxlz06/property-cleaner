"""A temporary database for every web test."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.main import app


@pytest.fixture
def engine(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    yield engine
    engine.dispose()


@pytest.fixture
def client(engine, monkeypatch):
    monkeypatch.setattr("app.main.engine", engine)  # never local.db or DATABASE_URL
    with TestClient(app) as client:
        yield client


@pytest.fixture
def db(client, engine):
    with Session(engine) as session:
        yield session
