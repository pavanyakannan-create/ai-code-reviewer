import pytest

import main
import models
from database import SessionLocal

VALID_URL = "https://github.com/acme/demo"


def auth_header(client, username="alice"):
    client.post("/signup", json={"username": username, "password": "pw12345"})
    response = client.post("/login", json={"username": username, "password": "pw12345"})
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def set_all_status(status):
    db = SessionLocal()
    db.query(models.Repository).update({"status": status})
    db.commit()
    db.close()


@pytest.fixture
def indexed_ids(monkeypatch):
    calls = []
    monkeypatch.setattr(main, "index_repository", calls.append)
    return calls


def test_repositories_require_token(client):
    response = client.get("/repositories")
    assert response.status_code in (401, 403)


def test_add_repository_queues_indexing(client, indexed_ids):
    headers = auth_header(client)
    response = client.post("/repositories", json={"url": VALID_URL}, headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "acme/demo"
    assert body["status"] == "pending"
    assert indexed_ids == [body["id"]]


def test_add_repository_rejects_non_github_urls(client, indexed_ids):
    headers = auth_header(client)
    response = client.post(
        "/repositories", json={"url": "https://evil.com/acme/demo"}, headers=headers
    )
    assert response.status_code == 400
    assert indexed_ids == []


def test_duplicate_repository_rejected_even_with_different_url_spelling(client, indexed_ids):
    headers = auth_header(client)
    client.post("/repositories", json={"url": VALID_URL + ".git"}, headers=headers)
    set_all_status("ready")

    response = client.post("/repositories", json={"url": VALID_URL + "/"}, headers=headers)
    assert response.status_code == 400
    assert "already connected" in response.json()["detail"]


def test_only_one_repository_indexes_at_a_time(client, indexed_ids):
    headers = auth_header(client)
    client.post("/repositories", json={"url": VALID_URL}, headers=headers)

    response = client.post(
        "/repositories", json={"url": "https://github.com/acme/other"}, headers=headers
    )
    assert response.status_code == 400
    assert "still being indexed" in response.json()["detail"]


def test_repository_limit_per_user(client, indexed_ids):
    headers = auth_header(client)
    for number in range(3):
        response = client.post(
            "/repositories",
            json={"url": f"https://github.com/acme/demo{number}"},
            headers=headers,
        )
        assert response.status_code == 200
        set_all_status("ready")

    response = client.post(
        "/repositories", json={"url": "https://github.com/acme/demo4"}, headers=headers
    )
    assert response.status_code == 400
    assert "up to 3" in response.json()["detail"]


def test_list_shows_only_own_repositories(client, indexed_ids):
    alice = auth_header(client, "alice")
    bob = auth_header(client, "bob")
    client.post("/repositories", json={"url": VALID_URL}, headers=alice)

    assert len(client.get("/repositories", headers=alice).json()) == 1
    assert client.get("/repositories", headers=bob).json() == []


def test_delete_repository_only_by_owner(client, indexed_ids):
    alice = auth_header(client, "alice")
    bob = auth_header(client, "bob")
    repo_id = client.post(
        "/repositories", json={"url": VALID_URL}, headers=alice
    ).json()["id"]
    set_all_status("ready")

    assert client.delete(f"/repositories/{repo_id}", headers=bob).status_code == 404
    assert client.delete(f"/repositories/{repo_id}", headers=alice).status_code == 200
    assert client.get("/repositories", headers=alice).json() == []


def test_cannot_delete_repository_while_indexing(client, indexed_ids):
    headers = auth_header(client)
    repo_id = client.post(
        "/repositories", json={"url": VALID_URL}, headers=headers
    ).json()["id"]

    response = client.delete(f"/repositories/{repo_id}", headers=headers)
    assert response.status_code == 400


def test_interrupted_indexing_is_marked_failed(client, indexed_ids):
    headers = auth_header(client)
    client.post("/repositories", json={"url": VALID_URL}, headers=headers)
    set_all_status("indexing")

    main.mark_interrupted_repositories()

    repo = client.get("/repositories", headers=headers).json()[0]
    assert repo["status"] == "failed"
    assert "interrupted" in repo["error"]