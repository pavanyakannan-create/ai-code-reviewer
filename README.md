# AI Code Reviewer

An AI-powered code review tool that analyzes submitted code for style issues, bugs, and security vulnerabilities — built to streamline the tedious, repetitive work of manual code review before integration.

## Features

- 🔍 Automated code review covering **style, bugs, and security issues**
- 🧠 AI-powered analysis using **Groq** via a **LangGraph** pipeline (parallel fan-out/fan-in for style/bug/security nodes)
- 🌐 Supports major programming languages (Python, JavaScript, Java, C/C++/C#, Go, Rust, Ruby, PHP, Swift, Kotlin, SQL)
- 🔐 User authentication (signup/login) with JWT-based session handling
- 📜 Review history — view past code submissions and their reviews per user
- 🖊️ Code editor with syntax highlighting and proper indentation (CodeMirror)
- 📝 Formatted review output (Markdown rendering with Tailwind Typography)

## Tech Stack

**Backend:** FastAPI, LangGraph, Groq, MySQL, JWT (python-jose), bcrypt
**Frontend:** React, Vite, TypeScript, Tailwind CSS, CodeMirror, ReactMarkdown

## Architecture

1. User submits code via the frontend (with selected language)
2. FastAPI `/review` endpoint (JWT-protected) receives the request
3. LangGraph pipeline runs three parallel review nodes — style, bugs, security — then merges results into a summary
4. Review is saved to MySQL, linked to the authenticated user
5. Frontend renders the formatted review and adds it to the user's history

## Setup

### Backend
\`\`\`bash
cd backend
pip install -r requirements.txt
# Configure .env: DATABASE_URL, GROQ_API_KEY, SECRET_KEY
uvicorn main:app --reload
\`\`\`

### Frontend
\`\`\`bash
cd frontend
npm install
npm run dev
\`\`\`

## Roadmap

- [ ] Conversational review — AI suggests corrected code and discusses it with the user
- [ ] UI improvements
- [ ] Deployment