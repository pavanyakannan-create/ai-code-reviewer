import os
import time
from collections import defaultdict, deque

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from groq import RateLimitError
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

import models
from auth import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from database import Base, SessionLocal, engine, get_db
from embeddings import embed_query
from graph import app_graph, chat_graph, expand_query, rag_graph
from ingestion import BRANCH_PATTERN, index_repository, parse_github_url
from retrieval import hybrid_search

# Create database tables
with engine.begin() as conn:
    conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
Base.metadata.create_all(bind=engine)

def mark_interrupted_repositories() -> None:
    """Indexing runs in the background, so a restart can leave repositories stuck."""
    db = SessionLocal()
    try:
        db.query(models.Repository).filter(
            models.Repository.status.in_(["pending", "indexing"])
        ).update(
            {
                "status": "failed",
                "error": "Indexing was interrupted. Please delete and reconnect the repository.",
            },
            synchronize_session=False,
        )
        db.commit()
    finally:
        db.close()


mark_interrupted_repositories()
# Create FastAPI application
app = FastAPI()


# Allow frontend to communicate with backend
ALLOWED_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:4173",
    "http://127.0.0.1:4173",
]
frontend_url = os.getenv("FRONTEND_URL")
if frontend_url:
    ALLOWED_ORIGINS.append(frontend_url)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.exception_handler(RateLimitError)
async def handle_llm_rate_limit(request, exc):
    return JSONResponse(
        status_code=429,
        content={"detail": "The free AI quota is used up for now. Please try again later."},
    )

# JWT authentication
bearer_scheme = HTTPBearer()


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db)
) -> models.User:

    token = credentials.credentials

    try:
        username = decode_access_token(token)
    except ValueError:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired token"
        )

    user = (
        db.query(models.User)
        .filter(models.User.username == username)
        .first()
    )

    if user is None:
        raise HTTPException(
            status_code=401,
            detail="User not found"
        )

    return user

# Simple per-user rate limit for /review (in memory, fine for a single instance)
REVIEW_LIMIT = 5
REVIEW_WINDOW_SECONDS = 60
_review_calls = defaultdict(deque)


def check_review_rate_limit(user_id: int) -> None:
    now = time.monotonic()
    calls = _review_calls[user_id]
    while calls and now - calls[0] > REVIEW_WINDOW_SECONDS:
        calls.popleft()
    if len(calls) >= REVIEW_LIMIT:
        raise HTTPException(
            status_code=429,
            detail="Too many reviews. Please wait a minute and try again.",
        )
    calls.append(now)
# Request model for code review
class CodeInput(BaseModel):
    code: str
    language: str
# Request model for connecting a repository
class RepositoryInput(BaseModel):
    url: str
    branch: str | None = None
# Request model for searching a repository
class SearchInput(BaseModel):
    query: str
    top_k: int = 5
# Request model for asking a question about a repository
class AskInput(BaseModel):
    question: str
# Request model for chat messages
class ChatInput(BaseModel):
    message: str

# Request model for signup/login
class UserCreate(BaseModel):
    username: str
    password: str


# -------------------------
# Health Checks
# -------------------------


@app.get("/health")
def health_check():
    return {"status": "ok"}





# -------------------------
# Signup
# -------------------------

@app.post("/signup")
def signup(
    user: UserCreate,
    db: Session = Depends(get_db)
):
    existing = (
        db.query(models.User)
        .filter(models.User.username == user.username)
        .first()
    )

    if existing:
        raise HTTPException(
            status_code=400,
            detail="Username already taken"
        )

    new_user = models.User(
        username=user.username,
        hashed_password=hash_password(user.password)
    )

    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    return {
        "id": new_user.id,
        "username": new_user.username
    }


# -------------------------
# Login
# -------------------------

@app.post("/login")
def login(
    user: UserCreate,
    db: Session = Depends(get_db)
):
    db_user = (
        db.query(models.User)
        .filter(models.User.username == user.username)
        .first()
    )

    if not db_user or not verify_password(
        user.password,
        db_user.hashed_password
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid username or password"
        )

    token = create_access_token({
        "sub": db_user.username
    })

    return {
        "access_token": token,
        "token_type": "bearer"
    }


# -------------------------
# Code Review
# -------------------------

@app.post("/review")
def review_code(
    input: CodeInput,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    check_review_rate_limit(current_user.id)
    result = app_graph.invoke({
        "code": input.code,
        "language": input.language,
        "style_review": "",
        "bug_review": "",
        "security_review": "",
        "summary": ""
    })

    review = models.Review(
        code_snippet=input.code,
        review_result=result["summary"],
        user_id=current_user.id
    )

    db.add(review)
    db.commit()
    db.refresh(review)

    return {
        "id": review.id,
        "summary": review.review_result
    }


# -------------------------
# Review History
# -------------------------

@app.get("/reviews")
def get_reviews(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    reviews = (
        db.query(models.Review)
        .filter(models.Review.user_id == current_user.id)
        .order_by(models.Review.id.desc())
        .all()
    )

    return [
        {
            "id": review.id,
            "code_snippet": review.code_snippet,
            "review_result": review.review_result
        }
        for review in reviews
    ]

# -------------------------
# Conversational follow-ups
# -------------------------

MAX_HISTORY_MESSAGES = 10
MAX_MESSAGE_LENGTH = 2000


def get_owned_review(db: Session, review_id: int, user: models.User) -> models.Review:
    review = (
        db.query(models.Review)
        .filter(models.Review.id == review_id, models.Review.user_id == user.id)
        .first()
    )
    if review is None:
        raise HTTPException(status_code=404, detail="Review not found")
    return review


@app.post("/reviews/{review_id}/chat")
def chat_about_review(
    review_id: int,
    body: ChatInput,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    review = get_owned_review(db, review_id, current_user)

    question = body.message.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Message cannot be empty")
    if len(question) > MAX_MESSAGE_LENGTH:
        raise HTTPException(status_code=400, detail="Message is too long")

    check_review_rate_limit(current_user.id)

    recent = (
        db.query(models.ChatMessage)
        .filter(models.ChatMessage.review_id == review.id)
        .order_by(models.ChatMessage.id.desc())
        .limit(MAX_HISTORY_MESSAGES)
        .all()
    )
    history = [{"role": m.role, "content": m.content} for m in reversed(recent)]

    result = chat_graph.invoke({
        "code": review.code_snippet,
        "review": review.review_result or "",
        "history": history,
        "question": question,
        "answer": ""
    })
    answer = result["answer"]

    db.add(models.ChatMessage(
        review_id=review.id, user_id=current_user.id, role="user", content=question
    ))
    db.add(models.ChatMessage(
        review_id=review.id, user_id=current_user.id, role="assistant", content=answer
    ))
    db.commit()

    return {"answer": answer}


@app.get("/reviews/{review_id}/messages")
def get_review_messages(
    review_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    review = get_owned_review(db, review_id, current_user)

    messages = (
        db.query(models.ChatMessage)
        .filter(models.ChatMessage.review_id == review.id)
        .order_by(models.ChatMessage.id.asc())
        .all()
    )

    return [{"id": m.id, "role": m.role, "content": m.content} for m in messages]

# -------------------------
# Repositories (RAG sources)
# -------------------------

MAX_REPOSITORIES_PER_USER = 3


def repository_to_dict(repo: models.Repository) -> dict:
    return {
        "id": repo.id,
        "name": repo.name,
        "url": repo.url,
        "branch": repo.branch,
        "status": repo.status,
        "error": repo.error,
        "file_count": repo.file_count,
        "chunk_count": repo.chunk_count,
    }


def get_owned_repository(
    db: Session, repo_id: int, user: models.User
) -> models.Repository:
    repo = (
        db.query(models.Repository)
        .filter(models.Repository.id == repo_id, models.Repository.user_id == user.id)
        .first()
    )
    if repo is None:
        raise HTTPException(status_code=404, detail="Repository not found")
    return repo


@app.post("/repositories")
def add_repository(
    body: RepositoryInput,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    try:
        owner, name = parse_github_url(body.url)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    branch = body.branch.strip() if body.branch else None
    if branch and not BRANCH_PATTERN.match(branch):
        raise HTTPException(status_code=400, detail="Invalid branch name")

    url = f"https://github.com/{owner}/{name}"

    existing = (
        db.query(models.Repository)
        .filter(models.Repository.user_id == current_user.id)
        .all()
    )
    if any(repo.url == url for repo in existing):
        raise HTTPException(status_code=400, detail="This repository is already connected")
    if any(repo.status in ("pending", "indexing") for repo in existing):
        raise HTTPException(
            status_code=400,
            detail="Another repository is still being indexed. Please wait for it to finish.",
        )
    if len(existing) >= MAX_REPOSITORIES_PER_USER:
        raise HTTPException(
            status_code=400,
            detail=f"You can connect up to {MAX_REPOSITORIES_PER_USER} repositories. Delete one first.",
        )

    repo = models.Repository(
        user_id=current_user.id,
        url=url,
        name=f"{owner}/{name}",
        branch=branch,
        status="pending",
    )
    db.add(repo)
    db.commit()
    db.refresh(repo)

    background_tasks.add_task(index_repository, repo.id)
    return repository_to_dict(repo)


@app.get("/repositories")
def list_repositories(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    repos = (
        db.query(models.Repository)
        .filter(models.Repository.user_id == current_user.id)
        .order_by(models.Repository.id.desc())
        .all()
    )
    return [repository_to_dict(repo) for repo in repos]


@app.delete("/repositories/{repo_id}")
def delete_repository(
    repo_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    repo = get_owned_repository(db, repo_id, current_user)
    if repo.status in ("pending", "indexing"):
        raise HTTPException(
            status_code=400, detail="This repository is still being indexed"
        )

    db.delete(repo)
    db.commit()
    return {"deleted": True}

MAX_QUERY_LENGTH = 500
MAX_TOP_K = 10


@app.post("/repositories/{repo_id}/search")
def search_repository(
    repo_id: int,
    body: SearchInput,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    repo = get_owned_repository(db, repo_id, current_user)
    if repo.status != "ready":
        raise HTTPException(status_code=400, detail="This repository is not ready yet")

    query = body.query.strip()
    if not query:
        raise HTTPException(status_code=400, detail="Query cannot be empty")
    if len(query) > MAX_QUERY_LENGTH:
        raise HTTPException(status_code=400, detail="Query is too long")

    top_k = max(1, min(body.top_k, MAX_TOP_K))
    results = hybrid_search(db, repo.id, query, embed_query(query), top_k)
    return {"results": results}

ASK_TOP_K = 5


@app.post("/repositories/{repo_id}/ask")
def ask_repository(
    repo_id: int,
    body: AskInput,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    repo = get_owned_repository(db, repo_id, current_user)
    if repo.status != "ready":
        raise HTTPException(status_code=400, detail="This repository is not ready yet")

    question = body.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty")
    if len(question) > MAX_QUERY_LENGTH:
        raise HTTPException(status_code=400, detail="Question is too long")

    check_review_rate_limit(current_user.id)

    search_text = expand_query(question)
    chunks = hybrid_search(db, repo.id, search_text, embed_query(search_text), ASK_TOP_K)
    result = rag_graph.invoke({
        "question": question,
        "chunks": chunks,
        "answer": "",
        "sources": []
    })
    return {"answer": result["answer"], "sources": result["sources"]}