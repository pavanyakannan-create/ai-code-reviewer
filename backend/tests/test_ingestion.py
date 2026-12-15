import io
import zipfile

import pytest

import ingestion
import models
from database import SessionLocal


def make_zip(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def fake_embed(texts):
    return [[0.1] * models.EMBEDDING_DIM for _ in texts]


def make_repo(db):
    user = models.User(username="ingest_user", hashed_password="x")
    db.add(user)
    db.commit()
    repo = models.Repository(
        user_id=user.id, url="https://github.com/acme/demo", name="acme/demo"
    )
    db.add(repo)
    db.commit()
    return repo


def test_parse_github_url_accepts_valid_urls():
    assert ingestion.parse_github_url("https://github.com/acme/demo") == ("acme", "demo")
    assert ingestion.parse_github_url("https://github.com/acme/demo.git") == ("acme", "demo")
    assert ingestion.parse_github_url("https://github.com/acme/demo/") == ("acme", "demo")


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.com/acme/demo",
        "http://github.com/acme/demo",
        "https://github.com/acme",
        "https://github.com/acme/demo/tree/main",
        "not a url",
    ],
)
def test_parse_github_url_rejects_other_hosts_and_paths(url):
    with pytest.raises(ValueError):
        ingestion.parse_github_url(url)


def test_iter_repo_files_filters_and_strips_top_folder():
    archive = make_zip({
        "demo-main/app.py": "def hello():\n    return 'hi'\n",
        "demo-main/README.md": "# Demo\nA small demo.\n",
        "demo-main/node_modules/lib/index.js": "module.exports = 1\n",
        "demo-main/logo.png": b"\x89PNG\x00\x00binary",
        "demo-main/package-lock.json": "{}",
    })
    paths = [path for path, _ in ingestion.iter_repo_files(archive)]
    assert sorted(paths) == ["README.md", "app.py"]


def test_index_repository_stores_chunks(monkeypatch):
    archive = make_zip({"demo-main/app.py": "def hello():\n    return 'hi'\n"})
    monkeypatch.setattr(ingestion, "download_repo_zip", lambda owner, name, branch=None: (archive, "main"))
    monkeypatch.setattr(ingestion, "embed_texts", fake_embed)

    db = SessionLocal()
    repo = make_repo(db)
    ingestion.index_repository(repo.id)

    db.refresh(repo)
    assert repo.status == "ready"
    assert repo.branch == "main"
    assert repo.file_count == 1
    assert repo.chunk_count == 1
    assert db.query(models.CodeChunk).filter_by(repository_id=repo.id).count() == 1
    db.close()


def test_index_repository_records_failure(monkeypatch):
    def failing_download(owner, name, branch=None):
        raise ValueError("Could not find that repository or its main/master branch. Is it public?")

    monkeypatch.setattr(ingestion, "download_repo_zip", failing_download)

    db = SessionLocal()
    repo = make_repo(db)
    ingestion.index_repository(repo.id)

    db.refresh(repo)
    assert repo.status == "failed"
    assert "Could not find" in repo.error
    assert db.query(models.CodeChunk).filter_by(repository_id=repo.id).count() == 0
    db.close()