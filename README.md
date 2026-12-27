# AI Code Reviewer

A full-stack web app where users sign up, paste code, and get an AI review covering style, bugs, and security, summarised in one short report. Users can ask follow-up questions about any review. A second mode lets users connect a public GitHub repository and ask questions about it, such as "which file handles login?", and get an answer with cited files and line ranges, or "I don't have enough information" when the code doesn't say.

**Live demo:** https://ai-code-reviewer-app-fury.onrender.com
**API docs:** https://ai-code-reviewer-api-mvy6.onrender.com/docs


> The app runs on free tiers. The backend sleeps when idle, so the first request after a pause can take up to a minute. The free LLM plan also has a daily request cap, so if you see a message that the AI quota is used up, please try again later.

## Architecture

![Login](docs/architecture.png)




## Features

- JWT authentication (signup and login, passwords hashed with bcrypt)
- LangGraph review workflow: style, bug, and security checks combined into one short summary
- Follow-up chat about any review, using the original code, the review, and recent messages as context
- Repository Q&A with cited sources, described below
- Per-user review history and chat history stored in PostgreSQL
- Ownership checks, so users can only read and chat about their own data
- Per-user rate limit (5 requests per minute) across reviews, chat, and repository questions
- Friendly error message when the free LLM quota is used up

## Repository Q&A: how it works

1. The user connects a public GitHub repository. The backend downloads it as a zip, skips dependencies, lock files, and binaries, and splits the remaining files into overlapping chunks that keep their line numbers.
2. Each chunk is embedded (fastembed, 384 dimensions) and stored in PostgreSQL with pgvector, alongside a full-text search column.
3. When a question arrives, the LLM first expands it with code-style search terms such as likely function names and routes. The user's original wording is kept in the query.
4. Vector search and Postgres full-text search both run, and their results are merged with reciprocal rank fusion. The keyword list is down-weighted to 0.3.
5. The top 5 chunks go to a LangGraph flow that writes an answer citing excerpts as [1], [2], and so on. Citations are mapped back to real file paths and line ranges, and the answer is refused when the excerpts don't contain enough information.

Safeguards: only `https://github.com/owner/repo` URLs are accepted, a user can connect up to 3 repositories with one indexing at a time, repository size and chunk counts are capped, and all repository data is private to the user who added it.

## Tech stack

- **Backend:** Python, FastAPI, SQLAlchemy, JWT, bcrypt
- **AI:** LangGraph, Groq LLM, fastembed embeddings
- **Data:** PostgreSQL with pgvector and full-text search (Neon)
- **Frontend:** React, Vite, Tailwind CSS
- **DevOps and testing:** Docker, GitHub Actions, Render, pytest

## API overview

| Method | Endpoint | Description |
|---|---|---|
| POST | `/signup` | Create an account |
| POST | `/login` | Log in and receive a JWT |
| POST | `/review` | Submit code for review |
| GET | `/reviews` | List the user's past reviews |
| POST | `/reviews/{id}/chat` | Ask a follow-up question about a review |
| GET | `/reviews/{id}/messages` | Get the conversation for a review |
| POST | `/repositories` | Connect a GitHub repository and start indexing |
| GET | `/repositories` | List connected repositories and their status |
| DELETE | `/repositories/{id}` | Remove a repository and its indexed data |
| POST | `/repositories/{id}/search` | Return the best matching code chunks |
| POST | `/repositories/{id}/ask` | Answer a question with cited sources |
| GET | `/health` | Health check |

All endpoints except `/signup`, `/login`, and `/health` require a JWT.

## Evaluation

I measured retrieval and answer quality on questions I wrote about this repository: 36 answerable and 5 unanswerable, plus an 8-question held-out set. Full results and caveats are in [docs/eval-results.md](docs/eval-results.md).

- **Query expansion:** the right place in the top 5 results rose for hybrid search from 29 of 36 questions to between 31 and 35 of 36 across two runs, and for vector search from 32 to 34 of 36. The rewrites come from an LLM and differ between runs, so I treat single-run differences as noise.
- **Citation parsing:** on an earlier 28-question set, answers citing an expected file went from 7 to 22 after I found the model cites in several bracket styles and normalised them.
- **Hybrid versus vector search:** hybrid helped on exact-name questions, but across the full set it has not yet been shown to beat vector search alone.

## CI/CD

On every push and pull request, GitHub Actions:
1. lints the backend with Ruff,
2. runs the pytest suite against a Postgres service container with pgvector (LLM calls are mocked),
3. builds the Docker image and the frontend.

Render deploys each service only after these checks pass.

## Run locally

```bash
# 1. Database (Postgres with pgvector)
docker compose up -d db

# 2. Backend
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # Windows: copy .env.example .env, then fill in the values
uvicorn main:app --reload

# 3. Frontend (new terminal)
cd frontend
npm install
npm run dev
```

The first repository question downloads the embedding model (about 70 MB).

| Variable | Used by | Purpose |
|---|---|---|
| `DATABASE_URL` | backend | PostgreSQL connection string |
| `SECRET_KEY` | backend | Secret used to sign JWTs |
| `GROQ_API_KEY` | backend | API key for the Groq LLM |
| `FRONTEND_URL` | backend | Deployed frontend address, allowed by CORS |
| `VITE_API_URL` | frontend | Backend address (defaults to `http://127.0.0.1:8000`) |

## Tests

```bash
# one-time: create a separate test database (the tests drop and recreate its tables)
docker exec -it reviewer_db psql -U reviewer -d reviewer_db -c "CREATE DATABASE reviewer_test;"
docker exec -it reviewer_db psql -U reviewer -d reviewer_test -c "CREATE EXTENSION IF NOT EXISTS vector;"

cd backend
pip install -r requirements-dev.txt
pytest -q
```

To run the evaluation against a repository indexed in your local database:

```bash
python evaluate_rag.py --repo owner/name
python evaluate_rag.py --repo owner/name --rewrite --answers   # uses the Groq API
```

## Screenshots

### Login
![Login](docs/login.png)

### Review result
![Review result](docs/review.png)

### Follow-up chat
![Follow-up chat](docs/chat.png)

### History
![History](docs/history.png)

### Connected repositories
![Repositories](docs/repository.png)

### Repository question with cited sources
![Repository answer](docs/repo-answer.png)

## Known limitations

- The evaluation sets are small and written by me, so the numbers show direction, not proof.
- LLM query rewrites vary between runs, which makes single measurements noisy. I plan to freeze the rewrites so changes can be compared fairly.
- Hybrid search has not yet shown a clear benefit over vector search alone on my data.
- Only public GitHub repositories are supported, and an indexed repository is a snapshot. It is not updated automatically when the code changes.
- Free tiers limit usage: the LLM plan has a daily request cap, and the hosts add cold-start delays.

## Next steps

- Follow-up questions in the repository chat
- Database migrations with Alembic
- Function-aware chunking, so a route and its function stay together
- Streaming responses