# AI Code Reviewer

A full-stack web app where users sign up, submit code, and get an AI-generated review covering style, bugs, and security, with a short summary. Reviews are saved per user, and users can ask follow-up questions about any review in a chat.

**Live demo:** https://ai-code-reviewer-app-fury.onrender.com
**API docs:** https://ai-code-reviewer-api-mvy6.onrender.com/docs

> The backend runs on a free tier and sleeps when idle, so the first request after a pause can take up to a minute.

## Architecture

<!-- REPLACE the file name below with your diagram image -->
![Architecture diagram](C:\Users\Pavanya\ai-code-reviewer\docs\architecutre.png)

## Features

- JWT authentication (signup and login, passwords hashed with bcrypt)
- LangGraph review workflow that produces style, bug, and security reviews and combines them into one summary
- Conversational follow-ups: ask questions about a review (for example "show me a fixed version"). The original code, the review, and the recent conversation are passed to the model as context
- Per-user review history and chat history stored in PostgreSQL
- Ownership checks, so users can only read and chat about their own reviews
- Per-user rate limit on review and chat requests (5 per minute) to protect the free LLM quota
- CORS configured through environment variables

## Tech stack

| Layer | Tools |
|---|---|
| Frontend | React, Vite, Tailwind CSS |
| Backend | Python, FastAPI, SQLAlchemy, LangGraph, Groq |
| Database | PostgreSQL (Neon) |
| DevOps | Docker, Docker Compose, GitHub Actions, Render |
| Testing | pytest, FastAPI TestClient |

## API overview

| Method | Endpoint | Description |
|---|---|---|
| POST | `/signup` | Create an account |
| POST | `/login` | Log in and receive a JWT |
| POST | `/review` | Submit code for review (auth required) |
| GET | `/reviews` | List the user's past reviews (auth required) |
| POST | `/reviews/{id}/chat` | Ask a follow-up question about a review (auth required) |
| GET | `/reviews/{id}/messages` | Get the conversation for a review (auth required) |
| GET | `/health` | Health check |

## CI/CD

On every push, GitHub Actions:
1. lints the backend with Ruff,
2. runs the pytest suite against a Postgres service container (the LLM calls are mocked),
3. builds the Docker image and the frontend.

The tests cover authentication, review history isolation between users, rate limiting, and the chat endpoints. Render deploys each service only after these checks pass.

## Run locally

```bash
# 1. Database
docker compose up -d db

# 2. Backend (from /backend)
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # then fill in the values
uvicorn main:app --reload

# 3. Frontend (from /frontend)
npm install
npm run dev
```

Environment variables the backend reads:

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL connection string |
| `SECRET_KEY` | Secret used to sign JWTs |
| `GROQ_API_KEY` | API key for the Groq LLM |
| `FRONTEND_URL` | Deployed frontend address, allowed by CORS |

The frontend reads `VITE_API_URL` (the backend address). It defaults to `http://127.0.0.1:8000` for local development.

## Tests

```bash
cd backend
pip install -r requirements-dev.txt
pytest -q
```

## Screenshots


### Login
![Login](C:\Users\Pavanya\ai-code-reviewer\docs\login pg.png)

### Review result
![Review result](C:\Users\Pavanya\ai-code-reviewer\docs\review.png)

### Follow-up chat
![Follow-up chat](C:\Users\Pavanya\ai-code-reviewer\docs\follow up.png)

### History
![History](C:\Users\Pavanya\ai-code-reviewer\docs\history.png)

## What I would add next

- Database migrations with Alembic
- Streaming responses in the chat