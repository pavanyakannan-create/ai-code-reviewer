import httpx
from groq import RateLimitError

import graph
import main
import models
from database import SessionLocal

NO_ANSWER = graph.NO_ANSWER

CHUNKS = [
    {"file_path": "auth.py", "start_line": 10, "end_line": 20,
     "content": "def create_access_token(): ..."},
    {"file_path": "db.py", "start_line": 1, "end_line": 9,
     "content": "engine = create_engine()"},
]


class FakeResponse:
    def __init__(self, content):
        self.content = content


class FakeLLM:
    def __init__(self, reply):
        self.reply = reply
        self.calls = []

    def invoke(self, messages):
        self.calls.append(messages)
        return FakeResponse(self.reply)


def run_graph(question, chunks):
    return graph.rag_graph.invoke(
        {"question": question, "chunks": chunks, "answer": "", "sources": []}
    )


def unit(position):
    vector = [0.0] * models.EMBEDDING_DIM
    vector[position] = 1.0
    return vector


def auth_header(client, username="alice"):
    client.post("/signup", json={"username": username, "password": "pw12345"})
    response = client.post("/login", json={"username": username, "password": "pw12345"})
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def make_repo(db, username="alice", status="ready"):
    user = db.query(models.User).filter_by(username=username).first()
    if user is None:
        user = models.User(username=username, hashed_password="x")
        db.add(user)
        db.commit()
    repo = models.Repository(
        user_id=user.id, url=f"https://github.com/{username}/demo",
        name=f"{username}/demo", status=status,
    )
    db.add(repo)
    db.commit()
    return repo


def add_chunk(db, repo, path, content, vector):
    db.add(models.CodeChunk(
        repository_id=repo.id, file_path=path, start_line=1,
        end_line=10, content=content, embedding=vector,
    ))
    db.commit()


# ---------- graph tests (the model is faked) ----------

def test_no_chunks_abstains_without_calling_the_model(monkeypatch):
    fake = FakeLLM("should not be used")
    monkeypatch.setattr(graph, "llm", fake)

    result = run_graph("anything", [])

    assert result["answer"] == NO_ANSWER
    assert result["sources"] == []
    assert fake.calls == []


def test_insufficient_marker_becomes_a_clean_abstention(monkeypatch):
    monkeypatch.setattr(graph, "llm", FakeLLM("INSUFFICIENT_CONTEXT"))

    result = run_graph("how are emails sent?", CHUNKS)

    assert result["answer"] == NO_ANSWER
    assert result["sources"] == []


def test_answer_returns_only_cited_sources(monkeypatch):
    monkeypatch.setattr(
        graph, "llm", FakeLLM("Tokens are created in create_access_token [1].")
    )

    result = run_graph("where is the token created?", CHUNKS)

    assert result["sources"] == [
        {"number": 1, "file_path": "auth.py", "start_line": 10, "end_line": 20}
    ]


def test_invented_citation_numbers_are_ignored(monkeypatch):
    monkeypatch.setattr(graph, "llm", FakeLLM("See [1] and also [7]."))

    result = run_graph("question", CHUNKS)

    assert len(result["sources"]) == 1


def test_excerpts_are_numbered_with_paths_and_lines(monkeypatch):
    fake = FakeLLM("Answer [1]")
    monkeypatch.setattr(graph, "llm", fake)

    run_graph("question", CHUNKS)

    system_text = fake.calls[0][0].content
    assert "[1] auth.py (lines 10-20)" in system_text
    assert "[2] db.py (lines 1-9)" in system_text


# ---------- endpoint tests (the whole graph is faked) ----------

def test_ask_requires_token(client):
    response = client.post("/repositories/1/ask", json={"question": "login?"})
    assert response.status_code in (401, 403)


def test_ask_returns_answer_and_sources(client, monkeypatch):
    monkeypatch.setattr(main, "embed_query", lambda question: unit(0))
    headers = auth_header(client)
    db = SessionLocal()
    repo = make_repo(db)
    add_chunk(db, repo, "auth.py", "hash passwords with bcrypt", unit(0))
    repo_id = repo.id
    db.close()

    response = client.post(
        f"/repositories/{repo_id}/ask",
        json={"question": "how are passwords hashed?"},
        headers=headers,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["answer"].startswith("Fake answer")
    assert body["sources"][0]["file_path"] == "auth.py"
    assert main.rag_graph.last_state["chunks"][0]["file_path"] == "auth.py"


def test_ask_on_another_users_repository_is_not_found(client, monkeypatch):
    monkeypatch.setattr(main, "embed_query", lambda question: unit(0))
    auth_header(client, "alice")
    bob = auth_header(client, "bob")
    db = SessionLocal()
    repo_id = make_repo(db, "alice").id
    db.close()

    response = client.post(
        f"/repositories/{repo_id}/ask", json={"question": "login?"}, headers=bob
    )
    assert response.status_code == 404


def test_ask_requires_a_ready_repository(client, monkeypatch):
    monkeypatch.setattr(main, "embed_query", lambda question: unit(0))
    headers = auth_header(client)
    db = SessionLocal()
    repo_id = make_repo(db, status="indexing").id
    db.close()

    response = client.post(
        f"/repositories/{repo_id}/ask", json={"question": "login?"}, headers=headers
    )
    assert response.status_code == 400


def test_ask_rejects_empty_question(client, monkeypatch):
    monkeypatch.setattr(main, "embed_query", lambda question: unit(0))
    headers = auth_header(client)
    db = SessionLocal()
    repo_id = make_repo(db).id
    db.close()

    response = client.post(
        f"/repositories/{repo_id}/ask", json={"question": "   "}, headers=headers
    )
    assert response.status_code == 400


def test_ask_shares_the_rate_limit(client, monkeypatch):
    monkeypatch.setattr(main, "embed_query", lambda question: unit(0))
    headers = auth_header(client)
    db = SessionLocal()
    repo_id = make_repo(db).id
    db.close()

    for _ in range(5):
        response = client.post(
            f"/repositories/{repo_id}/ask", json={"question": "login?"}, headers=headers
        )
        assert response.status_code == 200
    response = client.post(
        f"/repositories/{repo_id}/ask", json={"question": "login?"}, headers=headers
    )
    assert response.status_code == 429

def test_extract_citation_numbers_reads_several_formats():
    assert graph.extract_citation_numbers("A [1] and [2, 3].") == [1, 2, 3]
    assert graph.extract_citation_numbers("A \u30101\u2020L7-L13\u3011 and \u30102\u3011.") == [1, 2]
    assert graph.extract_citation_numbers("No citations here") == []


def test_citations_are_normalised_in_the_answer(monkeypatch):
    reply = "Created in create_access_token\u30101\u2020L7-L13\u3011."
    monkeypatch.setattr(graph, "llm", FakeLLM(reply))

    result = run_graph("where is the token created?", CHUNKS)

    assert result["answer"] == "Created in create_access_token[1]."
    assert result["sources"][0]["file_path"] == "auth.py"

    
class FailingLLM:
    def invoke(self, messages):
        raise RuntimeError("model unavailable")


def test_expand_query_appends_the_rewrite(monkeypatch):
    monkeypatch.setattr(graph, "llm", FakeLLM("add_repository POST /repositories"))
    assert graph.expand_query("how do I connect a repo?") == (
        "how do I connect a repo?\nadd_repository POST /repositories"
    )


def test_expand_query_keeps_the_question_when_the_model_fails(monkeypatch):
    monkeypatch.setattr(graph, "llm", FailingLLM())
    assert graph.expand_query("how do I connect a repo?") == "how do I connect a repo?"


def test_rewrite_is_one_short_line(monkeypatch):
    monkeypatch.setattr(graph, "llm", FakeLLM("word " * 100 + "\n second line"))
    rewritten = graph.rewrite_query("question")
    assert "\n" not in rewritten
    assert len(rewritten) <= graph.MAX_REWRITE_CHARS


def test_ask_searches_with_the_expanded_query(client, monkeypatch):
    seen = []
    monkeypatch.setattr(main, "expand_query", lambda question: question + "\nextra code words")
    monkeypatch.setattr(main, "embed_query", lambda text: seen.append(text) or unit(0))
    headers = auth_header(client)
    db = SessionLocal()
    repo_id = make_repo(db).id
    db.close()

    client.post(f"/repositories/{repo_id}/ask", json={"question": "login?"}, headers=headers)

    assert seen == ["login?\nextra code words"]
    assert main.rag_graph.last_state["question"] == "login?"
class RateLimitedGraph:
    def invoke(self, state):
        response = httpx.Response(429, request=httpx.Request("POST", "https://api.groq.com"))
        raise RateLimitError("limit reached", response=response, body=None)


def test_llm_rate_limit_returns_a_friendly_429(client, monkeypatch):
    monkeypatch.setattr(main, "app_graph", RateLimitedGraph())
    headers = auth_header(client)
    response = client.post(
        "/review", json={"code": "x = 1", "language": "python"}, headers=headers
    )
    assert response.status_code == 429
    assert "quota" in response.json()["detail"]