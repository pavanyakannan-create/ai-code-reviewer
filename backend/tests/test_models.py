from sqlalchemy import func

import models
from database import SessionLocal


def make_repo(db):
    user = models.User(username="vector_user", hashed_password="x")
    db.add(user)
    db.commit()
    repo = models.Repository(user_id=user.id, url="https://github.com/a/b", name="a/b")
    db.add(repo)
    db.commit()
    return repo


def test_nearest_vector_is_returned_first():
    db = SessionLocal()
    repo = make_repo(db)
    dim = models.EMBEDDING_DIM
    near = [1.0] + [0.0] * (dim - 1)
    far = [0.0] * (dim - 1) + [1.0]
    db.add_all([
        models.CodeChunk(repository_id=repo.id, file_path="a.py", start_line=1,
                         end_line=5, content="near chunk", embedding=near),
        models.CodeChunk(repository_id=repo.id, file_path="b.py", start_line=1,
                         end_line=5, content="far chunk", embedding=far),
    ])
    db.commit()

    best = (
        db.query(models.CodeChunk)
        .order_by(models.CodeChunk.embedding.cosine_distance(near))
        .first()
    )
    assert best.content == "near chunk"
    db.close()


def test_full_text_search_matches_keyword():
    db = SessionLocal()
    repo = make_repo(db)
    vector = [0.1] * models.EMBEDDING_DIM
    db.add_all([
        models.CodeChunk(repository_id=repo.id, file_path="auth.py", start_line=1,
                         end_line=9, content="Hash passwords with bcrypt", embedding=vector),
        models.CodeChunk(repository_id=repo.id, file_path="db.py", start_line=1,
                         end_line=9, content="Open the database connection", embedding=vector),
    ])
    db.commit()

    matches = (
        db.query(models.CodeChunk)
        .filter(models.CodeChunk.search_vector.op("@@")(func.plainto_tsquery("english", "bcrypt")))
        .all()
    )
    assert [m.file_path for m in matches] == ["auth.py"]
    db.close()