import os

TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+psycopg2://reviewer:devpassword@localhost:5432/reviewer_test",
)
# Safety: the tests drop and recreate every table, so never run them on a real database
assert "test" in TEST_DATABASE_URL.rsplit("/", 1)[-1], (
    "Refusing to run tests on a non-test database"
)

# Set BEFORE importing the app, so tests never touch your real database.
# These values override .env, because load_dotenv() never replaces
# variables that already exist.
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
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

class FakeRagGraph:
    """Stands in for the RAG graph and remembers the last input it received."""

    last_state = None

    def invoke(self, state):
        self.last_state = state
        return {
            "answer": f"Fake answer to: {state['question']} [1]",
            "sources": [{"file_path": "auth.py", "start_line": 1, "end_line": 5}],
        }
class FakeChatGraph:
    """Stands in for the chat graph and remembers the last input it received."""

    last_state = None

    def invoke(self, state):
        self.last_state = state
        return {"answer": f"Fake answer to: {state['question']}"}


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    main._review_calls.clear()
    yield


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(main, "app_graph", FakeGraph())
    monkeypatch.setattr(main, "chat_graph", FakeChatGraph())
    monkeypatch.setattr(main, "rag_graph", FakeRagGraph())
    monkeypatch.setattr(main, "expand_query", lambda question: question)
    return TestClient(main.app)
