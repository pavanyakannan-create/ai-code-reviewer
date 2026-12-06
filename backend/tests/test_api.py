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