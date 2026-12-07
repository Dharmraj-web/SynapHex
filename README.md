# Synaphex — Autonomous Multi-Agent Research Intelligence Platform

Synaphex is a production-grade full-stack AI research intelligence platform. Given a research prompt and optional private reference documents, an orchestrated team of six specialized LangGraph agents plans the investigation, gathers deduplicated web evidence, performs hybrid `pgvector` RAG retrieval, fact-checks claims, runs bounded quality reviews, streams live progress over Server-Sent Events (SSE), and exports citation-backed PDF reports.

---

## Key Features

- **6-Agent LangGraph Workflow (`StateGraph`)** — Coordinates *Research Planner*, *Specialized Researchers*, *Data Analyst*, *Fact Checker*, *Critical Reviewer* (with a bounded revision loop back to planning), and *Report Writer*.
- **Web Research Engine & Prompt-Injection Sandboxing** — Combines Tavily API (optional) and DuckDuckGo (`ddgs`) + MediaWiki fallback, canonicalizes/deduplicates URLs, strips boilerplate HTML with `BeautifulSoup`, and wraps external text in `<untrusted_web_content>` boundaries.
- **Private Document RAG (`PostgreSQL + pgvector`)** — Upload `.pdf`, `.docx`, or `.txt` files for chunking, 768-dimensional Gemini embeddings (`gemini-embedding-001`), cosine-similarity vector retrieval, and grounded document Q&A with chunk citations.
- **Real-Time SSE Agent Monitoring** — Streams live `ResearchProject`, `AgentExecution`, `ResearchSource`, and `ResearchFinding` snapshots to the React workspace UI.
- **Exportable PDF Deliverables** — Renders structured executive summaries, analysis sections, and numbered references directly to downloadable PDF reports (`fpdf2`).
- **Strict User Isolation** — JWT authentication (`PyJWT` + `bcrypt`) with UUID primary keys and `user_id`-scoped queries across all projects, documents, vector chunks, and reports.

---

## Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Frontend** | React 19, TypeScript, Vite, Tailwind CSS v4 (Glassmorphism + Claymorphism UI), React Router, Lucide Icons, Framer Motion |
| **Backend** | FastAPI, Uvicorn, Pydantic v2 / pydantic-settings, SQLAlchemy 2.0, Alembic, `fpdf2`, `pypdf`, `python-docx` |
| **AI & Agents** | LangGraph (`StateGraph`), Google Gemini (`google-genai`), `tenacity` retries, Tavily / `ddgs` / `BeautifulSoup` |
| **Database** | Neon Serverless PostgreSQL 16 + `pgvector` (`vector(768)` HNSW + `TSVECTOR` GIN) |

---

## Project Structure

- `frontend/` — Vite + React + TypeScript application (`vercel.json` included for SPA routing)
- `backend/` — FastAPI API server, LangGraph multi-agent pipeline, RAG engine, PDF exporter, Alembic migrations, and `Dockerfile`
- `docs/` — Architecture and schema documentation ([`docs/database_schema.md`](docs/database_schema.md))

---

## Local Development Setup

### 1. Backend (`backend/`)

```bash
cd backend
python -m venv .venv

# Windows PowerShell
.\.venv\Scripts\Activate.ps1
# macOS / Linux
# source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
```

Edit `backend/.env` with your Neon `DATABASE_URL`, a secure `JWT_SECRET_KEY`, and your `GEMINI_API_KEY` (plus optional `TAVILY_API_KEY`).

Run database migrations and start FastAPI:

```bash
alembic upgrade head
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Run backend unit tests:

```bash
pytest -v
```

### 2. Frontend (`frontend/`)

```bash
cd frontend
npm install
npm run dev
```

By default, the frontend connects to `http://localhost:8000` (configurable via `VITE_API_BASE_URL`).

---

## ₹0 Deployment Guide (Neon + Render + Vercel)

### 1. Database — Neon PostgreSQL (Free Tier)
1. Create a free PostgreSQL 16 project on [Neon](https://neon.tech).
2. Enable `pgvector` in the Neon SQL Editor (`CREATE EXTENSION IF NOT EXISTS vector;`) or let the initial Alembic migration enable it automatically.
3. Copy the pooled connection string using the `postgresql+psycopg://...` scheme.

### 2. Backend — Render Web Service (Free Tier via `backend/Dockerfile`)
1. Create a new **Web Service** on [Render](https://render.com) connected to this repository.
2. Set **Root Directory** to `backend` and **Runtime** to **Docker** (uses `backend/Dockerfile`, which runs `alembic upgrade head` before starting `uvicorn`).
3. Configure environment variables in Render:
   - `APP_NAME=Synaphex API`
   - `ENVIRONMENT=production`
   - `DATABASE_URL=<your-neon-postgresql+psycopg-url>`
   - `CORS_ORIGINS=https://<your-vercel-domain>.vercel.app`
   - `JWT_SECRET_KEY=<long-random-64-char-hex-secret>`
   - `JWT_ALGORITHM=HS256`
   - `ACCESS_TOKEN_EXPIRE_MINUTES=60`
   - `GEMINI_API_KEY=<your-gemini-api-key>`
   - `GEMINI_MODEL=gemini-3.5-flash-lite`
   - `GEMINI_EMBEDDING_MODEL=gemini-embedding-001`
   - `LLM_MAX_CONCURRENCY=2`
   - `TAVILY_API_KEY=` *(optional)*
4. Verify deployment health at `https://<your-render-service>.onrender.com/health`.

### 3. Frontend — Vercel (Free Tier)
1. Import the repository in [Vercel](https://vercel.com) with **Root Directory** set to `frontend`.
2. Vercel auto-detects Vite (`npm run build`, output directory `dist`), and `frontend/vercel.json` handles React Router SPA rewrites to `/index.html`.
3. Add environment variable:
   - `VITE_API_BASE_URL=https://<your-render-service>.onrender.com`
4. Deploy and ensure `CORS_ORIGINS` on Render matches your live Vercel URL.
