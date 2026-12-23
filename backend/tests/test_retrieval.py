import main
import models
import retrieval
from database import SessionLocal


def unit(position):
    """A vector with a 1.0 at one position and zeros elsewhere."""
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
        user_id=user.id,
        url=f"https://github.com/{username}/demo",
        name=f"{username}/demo",
        status=status,
    )
    db.add(repo)
    db.commit()
    return repo


def add_chunk(db, repo, path, content, vector, start=1, end=10):
    db.add(models.CodeChunk(
        repository_id=repo.id, file_path=path, start_line=start,
        end_line=end, content=content, embedding=vector,
    ))
    db.commit()


# ---------- unit tests ----------

def test_rrf_rewards_ids_that_rank_well_in_both_lists():
    fused = retrieval.reciprocal_rank_fusion([[1, 2, 3], [3, 2, 9]])
    ids = [item_id for item_id, _ in fused]
    assert set(ids[:2]) == {2, 3}
    assert ids[-1] == 9


def test_build_tsquery_keeps_words_and_splits_identifiers():
    assert retrieval.build_tsquery("Where is get_current_user defined?") == (
        "where | is | get | current | user | defined"
    )
    assert retrieval.build_tsquery("!!! ??? ;") == ""
    assert retrieval.build_tsquery("a'; DROP TABLE users; --") == "drop | table | users"


# ---------- database tests ----------

def test_keyword_search_finds_identifier_but_not_unrelated_chunks():
    db = SessionLocal()
    repo = make_repo(db)
    add_chunk(db, repo, "main.py", "def get_current_user(token): ...", unit(0))
    add_chunk(db, repo, "db.py", "Open the database connection", unit(1))

    hits = retrieval.keyword_search(db, repo.id, "where is get_current_user defined?")
    assert [chunk.file_path for chunk in hits] == ["main.py"]
    db.close()


def test_hybrid_search_combines_meaning_and_keywords():
    db = SessionLocal()
    repo = make_repo(db)
    add_chunk(db, repo, "a.py", "alpha helper", unit(0))
    add_chunk(db, repo, "b.py", "hash passwords with bcrypt", unit(1))
    add_chunk(db, repo, "c.py", "gamma helper", unit(2))

    # The query vector points at a.py, and the word "bcrypt" matches b.py
    results = retrieval.hybrid_search(db, repo.id, "bcrypt", unit(0), top_k=2)

    assert {r["file_path"] for r in results} == {"a.py", "b.py"}
    by_path = {r["file_path"]: r for r in results}
    assert by_path["a.py"]["matched_by"] == ["vector"]
    assert by_path["b.py"]["matched_by"] == ["vector", "keyword"]
    db.close()


# ---------- endpoint tests ----------

def test_search_requires_token(client):
    response = client.post("/repositories/1/search", json={"query": "login"})
    assert response.status_code in (401, 403)


def test_search_returns_file_path_and_line_range(client, monkeypatch):
    monkeypatch.setattr(main, "embed_query", lambda question: unit(0))
    headers = auth_header(client)
    db = SessionLocal()
    repo = make_repo(db)
    add_chunk(db, repo, "auth.py", "def hash_password(): uses bcrypt", unit(0), start=10, end=20)
    add_chunk(db, repo, "db.py", "Open the database connection", unit(1))
    repo_id = repo.id
    db.close()

    response = client.post(
        f"/repositories/{repo_id}/search",
        json={"query": "how are passwords hashed?"},
        headers=headers,
    )
    assert response.status_code == 200
    first = response.json()["results"][0]
    assert first["file_path"] == "auth.py"
    assert (first["start_line"], first["end_line"]) == (10, 20)


def test_search_on_another_users_repository_is_not_found(client, monkeypatch):
    monkeypatch.setattr(main, "embed_query", lambda question: unit(0))
    auth_header(client, "alice")
    bob = auth_header(client, "bob")
    db = SessionLocal()
    repo = make_repo(db, "alice")
    repo_id = repo.id
    db.close()

    response = client.post(
        f"/repositories/{repo_id}/search", json={"query": "login"}, headers=bob
    )
    assert response.status_code == 404


def test_search_requires_a_ready_repository(client, monkeypatch):
    monkeypatch.setattr(main, "embed_query", lambda question: unit(0))
    headers = auth_header(client)
    db = SessionLocal()
    repo = make_repo(db, status="indexing")
    repo_id = repo.id
    db.close()

    response = client.post(
        f"/repositories/{repo_id}/search", json={"query": "login"}, headers=headers
    )
    assert response.status_code == 400


def test_search_rejects_empty_query(client, monkeypatch):
    monkeypatch.setattr(main, "embed_query", lambda question: unit(0))
    headers = auth_header(client)
    db = SessionLocal()
    repo = make_repo(db)
    repo_id = repo.id
    db.close()

    response = client.post(
        f"/repositories/{repo_id}/search", json={"query": "   "}, headers=headers
    )
    assert response.status_code == 400


def test_search_caps_top_k(client, monkeypatch):
    monkeypatch.setattr(main, "embed_query", lambda question: unit(0))
    headers = auth_header(client)
    db = SessionLocal()
    repo = make_repo(db)
    for number in range(12):
        add_chunk(db, repo, f"file{number}.py", "same words here", unit(0))
    repo_id = repo.id
    db.close()

    many = client.post(
        f"/repositories/{repo_id}/search", json={"query": "words", "top_k": 100}, headers=headers
    )
    one = client.post(
        f"/repositories/{repo_id}/search", json={"query": "words", "top_k": 0}, headers=headers
    )
    assert len(many.json()["results"]) == 10
    assert len(one.json()["results"]) == 1

def test_rrf_weight_lets_one_list_count_for_less():
    equal = retrieval.reciprocal_rank_fusion([[1, 2], [2, 1]])
    weighted = retrieval.reciprocal_rank_fusion([[1, 2], [2, 1]], weights=[1.0, 0.1])
    assert dict(equal)[1] == dict(equal)[2]
    assert weighted[0][0] == 1