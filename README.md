# Synaphex — Autonomous Multi-Agent Research Intelligence Platform

Synaphex is a full-stack AI research intelligence platform built with a tactile **3D Claymorphism UI** and **PWA** mobile installability. Given a research prompt and optional private reference documents, a **12-agent LangGraph pipeline** (`Research Planner`, `Web Researcher`, `Academic Researcher`, `News Researcher`, `Domain Researcher`, `Source Evaluator`, `Data Analyst`, `Fact Checker`, `Contradiction Detector`, `Critical Reviewer`, `Report Writer`, and `Quality Evaluator`) plans multi-track investigations, discovers multi-source evidence, scores 6-dimension source credibility, extracts and cross-verifies atomic claims, detects contradictions, fills critical gaps within hard budget guardrails, validates inline citations, evaluates 8 quality gates, streams real-time SSE telemetry, and exports cited Unicode-ready PDF and DOCX reports.

---

## System Architecture

```mermaid
flowchart TD
    U["React 19 + Vite PWA (3D Claymorphism UI)"] -->|JWT + REST / Single-Use SSE Ticket| API["FastAPI API + Proxy-Aware Rate Limiter"]
    API <-->|Optional REDIS_URL (GETDEL + INCR/EXPIRE)| REDIS[("Redis Multi-Worker Store / In-Memory Fallback")]
    API --> LG["12-Agent LangGraph Pipeline"]
    LG --> RP["Research Planner"]
    RP --> PAR["Parallel Researchers: Web / Academic / News / Domain + Hybrid RAG"]
    PAR --> SE["SourceDiscovery -> SourceRelevance -> SourceCredibility"]
    SE --> DA["Data Analyst"]
    DA --> FC["Fact Checker: ClaimExtraction + CrossSourceVerifier"]
    FC --> CD["Contradiction Detector"]
    CD --> CR["Critical Reviewer + GapDetector + BudgetGuardrails"]
    CR -->|Gaps & Budget OK| RP
    CR -->|Approved / Guardrail Stop| RW["Report Writer + CitationValidator"]
    RW --> QE["QualityEvaluatorAgent: 8 Weighted Criteria + Hard-Fail Gates"]
    QE --> DB[("Neon PostgreSQL 16 + pgvector")]
```

---

## Key Capabilities

- **12-Agent LangGraph Orchestrator:** `Research Planner`, parallel `Web / Academic / News / Domain` researchers, `Source Evaluator`, `Data Analyst`, `Fact Checker`, `Contradiction Detector`, `Critical Reviewer`, `Report Writer`, and `QualityEvaluatorAgent` scoring 8 weighted criteria with hard-fail citation gates.
- **1 GB Streaming Document Ingestion & Hybrid pgvector RAG:** Async `2 MB` chunked disk streaming (aborting >1 GB streams with HTTP `413`), page- and section-aware extraction (`PyMuPDF` / `pypdf` / `python-docx`), semantic overlap chunking, parallel batched Gemini embeddings, hybrid pgvector + `TSVECTOR` RRF retrieval, strictly document-only executive Markdown answers with clickable verbatim citations, persisted conversation history, starter prompts, and automatic status polling.
- **Multi-Worker Redis Infrastructure (`REDIS_URL` optional):** Atomic Redis `GETDEL` single-use SSE stream tickets and atomic `INCR` + `EXPIRE` distributed rate limiting per client IP (`X-Forwarded-For` / `X-Real-IP` proxy-aware), with automatic graceful fallback to in-memory stores in single-worker local dev.
- **Millisecond Startup & Auth Latency:** Instantaneous optimistic Auth hydration from cached session profile, route prefetching on `/login` & `/register`, thread-offloaded `bcrypt` hashing/verification (`BCRYPT_ROUNDS=10`), and pre-warmed persistent SQLAlchemy pools (`expire_on_commit=False`).
- **3D Claymorphism UI & Installable Vercel PWA:** Tactile Claymorphism design tokens, 60fps GPU-only animated split-screen Login & Sign Up (`prefers-reduced-motion` compliant), Noto Sans / Devanagari Unicode PDF (`fpdf2`) and DOCX (`python-docx`) exports, `vite-plugin-pwa` Service Worker (`NetworkOnly` on `/api/*`), real PNG maskable/Apple icons, and Vercel-safe rewrites.

---

## Database Schema Overview

Core PostgreSQL 16 + `pgvector` tables (see [`docs/database_schema.md`](docs/database_schema.md) and `backend/alembic/versions/`):
- `users`, `user_profiles` — JWT auth (`PyJWT` + `bcrypt`) with indexed unique emails and user isolation.
- `research_projects`, `research_tasks`, `agent_executions` — Investigation lifecycle, dynamic task plans, and per-role `AgentTrace` audit logs.
- `research_sources`, `source_evaluations` — Accepted sources with 6-dimension credibility breakdowns plus full accepted/rejected evaluation audit trail.
- `research_findings`, `verified_claims` — Grounded findings and atomic verified claims (`entity`, `metric_value`, `timeframe`, `supporting_passage`, `verification_label`, `supporting_source_ids`).
- `documents`, `document_chunks` — Up to 1 GB (`MAX_UPLOAD_SIZE_MB=1024`) streamed uploads with `vector(768)` HNSW and `TSVECTOR` GIN indexes plus page/section metadata.
- `generated_reports`, `research_conversations`, `usage_records` — Versioned reports, persisted Report & Document Q&A threads, and token metering.

---

## API Summary

| Area | Endpoints |
| :--- | :--- |
| **Auth** | `POST /api/v1/auth/register`, `POST /api/v1/auth/login`, `GET /api/v1/auth/me` |
| **Projects & Pipeline** | `POST/GET /api/v1/projects`, `GET/DELETE /api/v1/projects/{id}`, `POST /api/v1/projects/{id}/run`, `POST /api/v1/projects/{id}/cancel`, `POST /api/v1/projects/{id}/stream-ticket`, `GET /api/v1/projects/{id}/stream` |
| **Traceability & Intelligence** | `GET /api/v1/projects/{id}/executions`, `GET /api/v1/projects/{id}/sources`, `GET /api/v1/projects/{id}/sources/evaluations`, `GET /api/v1/projects/{id}/claims`, `GET /api/v1/projects/{id}/knowledge-graph` |
| **Reports & Exports** | `GET /api/v1/projects/{id}/report`, `GET /api/v1/projects/{id}/report/pdf`, `GET /api/v1/projects/{id}/report/docx`, `POST/GET /api/v1/projects/{id}/report/ask`, `GET /api/v1/projects/compare?ids=...` |
| **Documents & RAG** | `POST/GET /api/v1/documents`, `POST /api/v1/documents/{id}/retry`, `DELETE /api/v1/documents/{id}`, `POST/GET /api/v1/documents/{id}/ask`, `GET /api/v1/documents/{id}/conversations` |

---

## Local Development Setup

### 1. Backend (`backend/`)
```bash
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1   # Windows PowerShell
pip install -r requirements.txt
cp .env.example .env
alembic upgrade head
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Key environment variables in `backend/.env`:
- `REDIS_URL=` — Optional Redis URL (`redis://localhost:6379/0`) for multi-worker shared SSE tickets and distributed rate limiting (falls back gracefully to in-memory if unset).
- `JWT_SECRET_KEY=` — Long random HS256 secret (enforced `>= 32` chars on non-development startup).
- `MAX_UPLOAD_SIZE_MB=1024` — 1 GB streaming upload ceiling.
- `BCRYPT_ROUNDS=10` — Balanced fast password hashing rounds (offloaded to worker threads).
- `TAVILY_API_KEY=` / `EXA_API_KEY=` — Optional web discovery providers.

### 2. Frontend (`frontend/`)
```bash
cd frontend
npm install
npm run dev
```

### 3. Tests, Lint & Build
```bash
cd backend
.\.venv\Scripts\python.exe -m pytest -q

cd frontend
npm run lint
npm run build
```
