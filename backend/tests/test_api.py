import main


def signup(client, username="alice", password="pw12345"):
    return client.post("/signup", json={"username": username, "password": password})


def auth_header(client, username="alice", password="pw12345"):
    signup(client, username, password)
    response = client.post("/login", json={"username": username, "password": password})
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def review_payload():
    return {"code": "def add(a, b): return a - b", "language": "python"}


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_signup_creates_user(client):
    response = signup(client)
    assert response.status_code == 200
    assert response.json()["username"] == "alice"


def test_signup_duplicate_username_rejected(client):
    signup(client)
    response = signup(client)
    assert response.status_code == 400


def test_login_success_returns_token(client):
    signup(client)
    response = client.post("/login", json={"username": "alice", "password": "pw12345"})
    assert response.status_code == 200
    assert "access_token" in response.json()


def test_login_wrong_password_rejected(client):
    signup(client)
    response = client.post("/login", json={"username": "alice", "password": "wrong"})
    assert response.status_code == 401


def test_review_without_token_rejected(client):
    response = client.post("/review", json=review_payload())
    # Older FastAPI returns 403 here, newer returns 401
    assert response.status_code in (401, 403)


def test_review_with_token_returns_summary(client):
    headers = auth_header(client)
    response = client.post("/review", json=review_payload(), headers=headers)
    assert response.status_code == 200
    assert response.json()["summary"] == "Fake review summary"


def test_history_shows_only_own_reviews(client):
    alice = auth_header(client, "alice")
    bob = auth_header(client, "bob")
    client.post("/review", json=review_payload(), headers=alice)

    assert len(client.get("/reviews", headers=alice).json()) == 1
    assert client.get("/reviews", headers=bob).json() == []

def test_review_rate_limit(client):
    headers = auth_header(client)
    for _ in range(5):
        response = client.post("/review", json=review_payload(), headers=headers)
        assert response.status_code == 200
    response = client.post("/review", json=review_payload(), headers=headers)
    assert response.status_code == 429

def create_review(client, headers):
    response = client.post("/review", json=review_payload(), headers=headers)
    return response.json()["id"]


def test_chat_requires_token(client):
    response = client.post("/reviews/1/chat", json={"message": "hi"})
    assert response.status_code in (401, 403)


def test_chat_returns_answer_and_saves_messages(client):
    headers = auth_header(client)
    review_id = create_review(client, headers)

    response = client.post(
        f"/reviews/{review_id}/chat", json={"message": "Why is this a bug?"}, headers=headers
    )
    assert response.status_code == 200
    assert response.json()["answer"] == "Fake answer to: Why is this a bug?"

    messages = client.get(f"/reviews/{review_id}/messages", headers=headers).json()
    assert [m["role"] for m in messages] == ["user", "assistant"]


def test_chat_on_other_users_review_not_found(client):
    alice = auth_header(client, "alice")
    bob = auth_header(client, "bob")
    review_id = create_review(client, alice)

    response = client.post(
        f"/reviews/{review_id}/chat", json={"message": "hello"}, headers=bob
    )
    assert response.status_code == 404


def test_chat_empty_message_rejected(client):
    headers = auth_header(client)
    review_id = create_review(client, headers)

    response = client.post(
        f"/reviews/{review_id}/chat", json={"message": "   "}, headers=headers
    )
    assert response.status_code == 400


def test_chat_sends_previous_messages_as_history(client):
    headers = auth_header(client)
    review_id = create_review(client, headers)

    client.post(f"/reviews/{review_id}/chat", json={"message": "first"}, headers=headers)
    client.post(f"/reviews/{review_id}/chat", json={"message": "second"}, headers=headers)

    last_state = main.chat_graph.last_state
    assert last_state["question"] == "second"
    assert len(last_state["history"]) == 2