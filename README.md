# Synaphex 2.0 — Autonomous Multi-Agent Research Intelligence Platform

Synaphex 2.0 is a full-stack AI research intelligence platform. Given a research prompt and optional private reference documents, an 11-role multi-agent LangGraph pipeline plans the investigation, discovers multi-source web and academic evidence, filters noise and scores 6-dimension source credibility, extracts and cross-verifies atomic claims, detects cross-source contradictions, fills critical research gaps within hard budget guardrails, validates inline citations, evaluates final quality gates, streams real-time progress over SSE, and exports cited PDF and DOCX reports.

---

## System Architecture

```mermaid
flowchart TD
    U[React 19 + Vite Workspace UI] -->|JWT + REST / SSE| API[FastAPI API + Rate Limiter]
    API --> LG[11-Role LangGraph Pipeline]
    LG --> RP[Research Planner]
    RP --> PAR[Parallel Researchers: Web / Academic / News / Domain + Hybrid RAG]
    PAR --> SE[Phase 1: SourceDiscovery -> SourceRelevance -> SourceCredibility]
    SE --> DA[Data Analyst]
    DA --> FC[Fact Checker: ClaimExtraction + CrossSourceVerifier]
    FC --> CD[Contradiction Detector]
    CD --> CR[Critical Reviewer + GapDetector + BudgetGuardrails]
    CR -->|Gaps & Budget OK| RP
    CR -->|Approved / Guardrail Stop| RW[Report Writer + CitationValidator]
    RW --> QE[QualityEvaluatorAgent: 8 Weighted Criteria + Hard-Fail Gates]
    QE --> DB[(Neon PostgreSQL 16 + pgvector)]
```

---

## Key Capabilities

- **Phase 1 — Research Intelligence Engine:** `SourceDiscoveryEngine` (Tavily, Exa, DuckDuckGo, Wikipedia, arXiv, Semantic Scholar with retries & caching), `SourceRelevanceEngine` (hard noise rejection for dictionary/disambiguation/paywall/off-topic pages + canonical/near-duplicate deduplication), and `SourceCredibilityEngine` (6-dimension scoring: Authority, Relevance, Recency, Evidence, Transparency, Independence).
- **Phase 2 — 11-Role Multi-Agent Orchestrator:** `Research Planner`, `Web Researcher`, `Academic Researcher`, `News Researcher`, `Domain Researcher`, `Source Evaluator`, `Data Analyst`, `Fact Checker`, `Contradiction Detector`, `Critical Reviewer`, and `Report Writer`, with `asyncio.Semaphore` parallelism, structured Pydantic handoffs, and graceful failure recovery.
- **Phase 3 — Evidence & Fact Verification:** Atomic claim extraction (`entity`, `metric_value`, `timeframe`, `supporting_passage`), cross-source verification (`verified`, `partially_verified`, `conflicting`, `unsupported`, `outdated`), and root-cause contradiction preservation.
- **Phase 4 — Autonomous Loop & Guardrails:** Automated `GapDetector` + hard execution guardrails (`max_iterations`, `max_execution_seconds`, `token_budget`, `api_call_limit`).
- **Phase 5 — Quality Evaluation Gates:** `QualityEvaluatorAgent` scoring 8 weighted criteria (100% total) with `Publish` (90–100), `Publish with Limitations` (80–89), `Additional Research Recommended` (65–79), `<65 Incomplete`, and mandatory hard-fail overrides for fabricated URLs or missing citations.
- **Phase 6 — Dynamic Reports & Exports:** `CitationValidator`, 20-section taxonomy report assembly, interactive clickable evidence drawer, **PDF export** (`fpdf2`), and **DOCX export** (`python-docx`).
- **Phase 7 & 11 — Live Workspace & Differentiators:** Research modes (`Quick`, `Standard`, `Deep`), live telemetry counters, `Agent Monitor`, `Source Explorer` (accepted + rejected), `Evidence Explorer`, `Knowledge Graph View`, `Report Comparison` (`/compare`), `Interactive Report Q&A`, and English/Hindi (`en`/`hi`) output.
- **Phase 8 & 9 — Hybrid RAG, Security & Reliability:** User-isolated `pgvector` hybrid retrieval combining private PDF/DOCX/TXT documents (`PyMuPDF` + `pypdf`) with web sources, provider-independent `LLMProvider` (`google` / `openai_compatible`), sliding-window rate limiting, TTL caching, SSE `Last-Event-ID` resume, duplicate run prevention, and cancellation (`POST /api/v1/projects/{id}/cancel` and `/api/v1/research/{id}/cancel`).

---

## Database Schema Overview

Core PostgreSQL 16 + `pgvector` tables (see [`docs/database_schema.md`](docs/database_schema.md) and `backend/alembic/versions/`):
- `users`, `user_profiles` — JWT auth (`PyJWT` + `bcrypt`) and user isolation.
- `research_projects`, `research_tasks`, `agent_executions` — Investigation lifecycle, dynamic task plans, and per-role `AgentTrace` audit logs.
- `research_sources`, `source_evaluations` — Accepted sources with 6-dimension credibility breakdowns plus full accepted/rejected evaluation audit trail (`relevance_score`, `decision_reason`, `credibility_score`).
- `research_findings`, `verified_claims` — Grounded findings and atomic verified claims (`entity`, `metric_value`, `timeframe`, `supporting_passage`, `verification_label`, `supporting_source_ids`).
- `documents`, `document_chunks` — 5 GB chunked uploads with `vector(768)` HNSW and `TSVECTOR` GIN indexes.
- `generated_reports`, `research_conversations`, `usage_records` — Versioned reports, grounded Q&A threads, and token metering.

---

## API Summary

| Area | Endpoints |
| :--- | :--- |
| **Auth** | `POST /api/v1/auth/register`, `POST /api/v1/auth/login`, `GET /api/v1/auth/me` |
| **Projects & Pipeline** | `POST/GET /api/v1/projects`, `GET/DELETE /api/v1/projects/{id}`, `POST /api/v1/projects/{id}/run`, `POST /api/v1/projects/{id}/cancel`, `POST /api/v1/research/{id}/cancel`, `GET /api/v1/projects/{id}/stream` (SSE with `Last-Event-ID`) |
| **Traceability & Intelligence** | `GET /api/v1/projects/{id}/executions`, `GET /api/v1/projects/{id}/sources`, `GET /api/v1/projects/{id}/sources/evaluations`, `GET /api/v1/projects/{id}/claims`, `GET /api/v1/projects/{id}/knowledge-graph` |
| **Reports & Exports** | `GET /api/v1/projects/{id}/report`, `GET /api/v1/projects/{id}/report/pdf`, `GET /api/v1/projects/{id}/report/docx`, `POST /api/v1/projects/{id}/report/ask`, `GET /api/v1/projects/compare?ids=...` |
| **Documents & RAG** | `POST/GET /api/v1/documents`, `DELETE /api/v1/documents/{id}`, `POST /api/v1/documents/{id}/ask` |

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

Optional environment variables in `backend/.env`:
- `TAVILY_API_KEY=` / `EXA_API_KEY=` — Activate Tavily and/or Exa discovery (falls back to DuckDuckGo + Wikipedia + arXiv + Semantic Scholar if unset).
- `LLM_PROVIDER=google` — Switchable to `openai_compatible` with `OPENAI_COMPATIBLE_BASE_URL`, `OPENAI_COMPATIBLE_API_KEY`, `OPENAI_COMPATIBLE_MODEL`.
- `RESEARCH_HTTP_TIMEOUT_SECONDS=12.0` — Discovery HTTP timeout.
- `RATE_LIMIT_ENABLED=true`, `RATE_LIMIT_REQUESTS_PER_MINUTE=180` — API rate limiter configuration.

### 2. Frontend (`frontend/`)
```bash
cd frontend
npm install
npm run dev
```

### 3. Tests & Benchmark Evaluation
Run the full backend test suite (includes the 30-question CI benchmark suite in `benchmarks/`):
```bash
cd backend
pytest -v
```
Run the standalone 30-question benchmark evaluation CLI:
```bash
python benchmarks/evaluate.py
```
Build and lint the frontend:
```bash
cd frontend
npm run lint
npm run build
```
