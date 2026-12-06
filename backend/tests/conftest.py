import os

# Set BEFORE importing the app, so tests never touch your real database.
# These values override .env, because load_dotenv() never replaces
# variables that already exist.
os.environ["DATABASE_URL"] = os.getenv("TEST_DATABASE_URL", "sqlite:///./test.db")
os.environ["SECRET_KEY"] = "test-secret-key"
os.environ.setdefault("GROQ_API_KEY", "test-key")

import pytest
from fastapi.testclient import TestClient

import main
from database import Base, engine


class FakeGraph:
    """Stands in for the LangGraph app so no Groq call is made."""

    def invoke(self, state):
        return {"summary": "Fake review summary"}


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    main._review_calls.clear()
    yield


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(main, "app_graph", FakeGraph())
    return TestClient(main.app)

