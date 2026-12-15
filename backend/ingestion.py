import io
import logging
import re
import zipfile
from datetime import UTC, datetime

import httpx

import models
from chunking import (
    chunk_file,
    embedding_text,
    is_probably_binary_or_minified,
    should_index,
)
from database import SessionLocal
from embeddings import embed_texts

logger = logging.getLogger(__name__)

MAX_ZIP_BYTES = 30_000_000
MAX_FILES = 300
MAX_CHUNKS = 800
EMBED_BATCH_SIZE = 32

GITHUB_URL_PATTERN = re.compile(
    r"^https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$"
)
BRANCH_PATTERN = re.compile(r"^[A-Za-z0-9._/-]{1,100}$")


def parse_github_url(url: str) -> tuple[str, str]:
    match = GITHUB_URL_PATTERN.match(url.strip())
    if not match:
        raise ValueError(
            "Enter a public GitHub repository URL like https://github.com/owner/repo"
        )
    return match.group(1), match.group(2)


def download_repo_zip(owner: str, repo: str, branch: str | None = None) -> tuple[bytes, str]:
    """Download a public repository as a zip. Returns the bytes and the branch used."""
    if branch and not BRANCH_PATTERN.match(branch):
        raise ValueError("Invalid branch name")
    branches = [branch] if branch else ["main", "master"]

    with httpx.Client(timeout=60, follow_redirects=True) as client:
        for name in branches:
            url = f"https://codeload.github.com/{owner}/{repo}/zip/refs/heads/{name}"
            with client.stream("GET", url) as response:
                if response.status_code == 404:
                    continue
                response.raise_for_status()
                data = bytearray()
                for part in response.iter_bytes():
                    data.extend(part)
                    if len(data) > MAX_ZIP_BYTES:
                        raise ValueError("Repository is too large to index (limit 30 MB)")
                return bytes(data), name

    raise ValueError(
        "Could not find that repository or its main/master branch. Is it public?"
    )


def iter_repo_files(zip_bytes: bytes):
    """Yield (path, text) for each file worth indexing, with the top folder removed."""
    count = 0
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            parts = info.filename.split("/", 1)
            if len(parts) < 2:
                continue
            path = parts[1]
            if not should_index(path, info.file_size):
                continue
            try:
                text = archive.read(info).decode("utf-8")
            except UnicodeDecodeError:
                continue
            if is_probably_binary_or_minified(text):
                continue
            yield path, text
            count += 1
            if count >= MAX_FILES:
                return


def build_chunks(files) -> list[dict]:
    records = []
    for path, text in files:
        for chunk in chunk_file(text):
            records.append({"file_path": path, **chunk})
            if len(records) >= MAX_CHUNKS:
                return records
    return records


def index_repository(repo_id: int) -> None:
    """Background job: download, chunk, embed, and store one repository."""
    db = SessionLocal()
    try:
        repo = db.get(models.Repository, repo_id)
        if repo is None:
            return
        repo.status = "indexing"
        repo.error = None
        db.commit()

        try:
            owner, name = parse_github_url(repo.url)
            zip_bytes, branch = download_repo_zip(owner, name, repo.branch)
            records = build_chunks(iter_repo_files(zip_bytes))
            if not records:
                raise ValueError("No indexable source files were found in this repository")

            db.query(models.CodeChunk).filter(
                models.CodeChunk.repository_id == repo.id
            ).delete()

            for start in range(0, len(records), EMBED_BATCH_SIZE):
                batch = records[start:start + EMBED_BATCH_SIZE]
                vectors = embed_texts(
                    [embedding_text(r["file_path"], r["content"]) for r in batch]
                )
                db.add_all([
                    models.CodeChunk(
                        repository_id=repo.id,
                        file_path=record["file_path"],
                        start_line=record["start_line"],
                        end_line=record["end_line"],
                        content=record["content"],
                        embedding=vector,
                    )
                    for record, vector in zip(batch, vectors)
                ])
                db.commit()

            repo.branch = branch
            repo.file_count = len({r["file_path"] for r in records})
            repo.chunk_count = len(records)
            repo.status = "ready"
            repo.indexed_at = datetime.now(UTC)
            db.commit()

        except Exception as error:
            db.rollback()
            if isinstance(error, ValueError):
                message = str(error)
            elif isinstance(error, httpx.HTTPError):
                message = "Could not download the repository from GitHub"
            else:
                logger.exception("Indexing repository %s failed", repo_id)
                message = "Indexing failed unexpectedly"

            db.query(models.CodeChunk).filter(
                models.CodeChunk.repository_id == repo_id
            ).delete()
            repo = db.get(models.Repository, repo_id)
            repo.status = "failed"
            repo.error = message[:500]
            db.commit()
    finally:
        db.close()
        