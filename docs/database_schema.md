# Synaphex — Database Schema Specification

This document defines the production PostgreSQL 16+ and `pgvector` database architecture for **Synaphex — Autonomous Multi-Agent Research Intelligence Platform**.

---

## 1. Database Strategy

### 1.1 Engine & Extensions
- **RDBMS:** PostgreSQL 16+
- **Vector Engine:** `pgvector` extension (`CREATE EXTENSION IF NOT EXISTS vector;`)
  - Embeddings use `vector(768)` aligned with Google Gemini `text-embedding-004` (768-dimensional dense vectors).
- **UUID Generation:** Built-in PostgreSQL 13+ `gen_random_uuid()` (`pgcrypto` not required, though compatible).
- **Full-Text Search:** Native PostgreSQL `TSVECTOR` with `english` text search configuration and `GIN` indexing to enable hybrid semantic + lexical retrieval.

### 1.2 Primary Key & Identifier Policy
- Every table uses a `UUID` primary key defaulting to `gen_random_uuid()`.
- Non-sequential UUIDs prevent resource ID enumeration across API endpoints (`/projects/{id}`, `/documents/{id}`, `/reports/{id}`).

### 1.3 Multi-Tenant User Isolation & Referential Integrity
- All top-level and hot-path resources (`user_profiles`, `research_projects`, `documents`, `document_chunks`, `research_conversations`, `usage_records`) carry an explicit `user_id` foreign key referencing `users(id)` with `ON DELETE CASCADE`.
- Project-owned execution artifacts (`research_tasks`, `agent_executions`, `research_sources`, `research_findings`, `verified_claims`, `generated_reports`) cascade automatically (`ON DELETE CASCADE`) when their parent `research_projects` row is deleted.
- Optional cross-references (such as `documents.project_id`, `research_conversations.project_id`, `research_conversations.document_id`, `usage_records.project_id`, `agent_executions.task_id`, and `research_findings.source_id`) use `ON DELETE SET NULL` so deleting a single project or task does not destroy a user's reusable document library, conversation history, or token usage audit trail.
- Deleting a `users` record cascades cleanly across all owned records.

### 1.4 Timestamp Standard
- All date/time columns use `TIMESTAMPTZ` (timestamp with time zone), stored in **UTC**.
- Creation timestamps default to `NOW()` (`CURRENT_TIMESTAMP AT TIME ZONE 'UTC'`).
- Mutable tables (`users`, `user_profiles`, `research_projects`) maintain `updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()` updated on row modification (via application ORM hook and/or database `BEFORE UPDATE` trigger).

### 1.5 Enum Types
Explicit PostgreSQL `ENUM` types (or `CHECK` constraints aligned with SQLAlchemy `Enum` definitions) enforce valid state transitions at the storage layer:
- `project_status_enum`: `'pending'`, `'planning'`, `'researching'`, `'analyzing'`, `'reviewing'`, `'completed'`, `'failed'`
- `task_status_enum`: `'pending'`, `'in_progress'`, `'completed'`, `'failed'`
- `source_type_enum`: `'web'`, `'document'`
- `verification_status_enum`: `'supported'`, `'partially_supported'`, `'unsupported'`, `'contradicted'`
- `document_file_type_enum`: `'pdf'`, `'docx'`, `'txt'`
- `document_processing_status_enum`: `'pending'`, `'processing'`, `'ready'`, `'failed'`
- `conversation_role_enum`: `'user'`, `'assistant'`

---

## 2. Entity-Relationship Diagram

```mermaid
erDiagram
    users ||--o| user_profiles : "has profile"
    users ||--o{ research_projects : "owns"
    users ||--o{ documents : "uploads"
    users ||--o{ document_chunks : "owns chunks"
    users ||--o{ research_conversations : "participates in"
    users ||--o{ usage_records : "incurs"

    research_projects ||--o{ research_tasks : "decomposes into"
    research_projects ||--o{ agent_executions : "tracks"
    research_projects ||--o{ research_sources : "collects"
    research_projects ||--o{ research_findings : "produces"
    research_projects ||--o{ verified_claims : "verifies"
    research_projects ||--o{ generated_reports : "generates"
    research_projects o|--o{ documents : "scopes optional"
    research_projects o|--o{ research_conversations : "contextualizes"
    research_projects o|--o{ usage_records : "attributes cost"

    research_tasks o|--o{ agent_executions : "executed by"
    research_tasks ||--o{ research_findings : "yields"

    research_sources o|--o{ research_findings : "evidences"

    documents ||--o{ document_chunks : "splits into"
    documents o|--o{ research_conversations : "grounds chat"

    users {
        uuid id PK
        varchar email UK
        varchar password_hash
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }

    user_profiles {
        uuid id PK
        uuid user_id UK,FK
        varchar full_name
        varchar organization
        varchar role
        jsonb preferences
        timestamptz created_at
        timestamptz updated_at
    }

    research_projects {
        uuid id PK
        uuid user_id FK
        varchar title
        text query
        project_status_enum status
        jsonb config
        integer review_iteration_count
        text error_message
        timestamptz created_at
        timestamptz updated_at
        timestamptz completed_at
    }

    research_tasks {
        uuid id PK
        uuid project_id FK
        varchar agent_type
        text task_description
        jsonb search_queries
        task_status_enum status
        integer priority
        timestamptz created_at
        timestamptz completed_at
    }

    agent_executions {
        uuid id PK
        uuid project_id FK
        uuid task_id FK
        varchar agent_name
        varchar status
        jsonb input_summary
        jsonb output_summary
        text error_message
        timestamptz started_at
        timestamptz completed_at
        integer duration_ms
    }

    research_sources {
        uuid id PK
        uuid project_id FK
        text url
        text normalized_url
        text title
        varchar domain
        timestamptz published_at
        text snippet
        text raw_content
        source_type_enum source_type
        timestamptz retrieved_at
    }

    research_findings {
        uuid id PK
        uuid project_id FK
        uuid task_id FK
        uuid source_id FK
        varchar agent_name
        varchar category
        text finding_text
        varchar confidence_level
        timestamptz created_at
    }

    verified_claims {
        uuid id PK
        uuid project_id FK
        text claim_text
        verification_status_enum verification_status
        jsonb supporting_source_ids
        text contradiction_notes
        double_precision confidence_score
        timestamptz created_at
    }

    documents {
        uuid id PK
        uuid user_id FK
        uuid project_id FK
        varchar filename
        document_file_type_enum file_type
        bigint file_size_bytes
        text storage_path
        document_processing_status_enum processing_status
        text error_message
        timestamptz created_at
    }

    document_chunks {
        uuid id PK
        uuid document_id FK
        uuid user_id FK
        integer chunk_index
        text content
        jsonb metadata
        vector_768 embedding
        tsvector search_tsv
        timestamptz created_at
    }

    generated_reports {
        uuid id PK
        uuid project_id FK
        integer version
        text executive_summary
        text full_markdown
        jsonb structured_sections
        jsonb citations
        text pdf_path
        timestamptz created_at
    }

    research_conversations {
        uuid id PK
        uuid user_id FK
        uuid project_id FK
        uuid document_id FK
        conversation_role_enum role
        text message
        jsonb source_references
        timestamptz created_at
    }

    usage_records {
        uuid id PK
        uuid user_id FK
        uuid project_id FK
        varchar provider
        varchar model_name
        varchar operation_type
        integer input_tokens
        integer output_tokens
        integer latency_ms
        timestamptz created_at
    }
```

---

## 3. Detailed Table Specifications

### 3.1 `users`
**Purpose:** Core authentication and account identity table. Owns all top-level user resources.

| Column | Data Type | Constraints | Foreign Key | Description |
| :--- | :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY DEFAULT gen_random_uuid()` | — | Unique user identifier |
| `email` | `VARCHAR(320)` | `NOT NULL UNIQUE` | — | Normalized lowercase login email address |
| `password_hash` | `VARCHAR(255)` | `NOT NULL` | — | Argon2id / bcrypt salted password hash |
| `is_active` | `BOOLEAN` | `NOT NULL DEFAULT TRUE` | — | Account active/soft-disabled status |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` | — | Account creation timestamp (UTC) |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` | — | Last account update timestamp (UTC) |

---

### 3.2 `user_profiles`
**Purpose:** Extended user metadata, organizational context, and UI/research preferences separated from authentication credentials.

| Column | Data Type | Constraints | Foreign Key | Description |
| :--- | :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY DEFAULT gen_random_uuid()` | — | Profile identifier |
| `user_id` | `UUID` | `NOT NULL UNIQUE` | `users(id) ON DELETE CASCADE` | 1:1 reference to owning user |
| `full_name` | `VARCHAR(150)` | `NULL` | — | Display name |
| `organization` | `VARCHAR(150)` | `NULL` | — | Company, lab, or institution name |
| `role` | `VARCHAR(100)` | `NULL` | — | User role (e.g., Researcher, Analyst) |
| `preferences` | `JSONB` | `NOT NULL DEFAULT '{}'::jsonb` | — | Default citation style, depth, theme, model prefs |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` | — | Profile creation timestamp (UTC) |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` | — | Last profile update timestamp (UTC) |

---

### 3.3 `research_projects`
**Purpose:** Root aggregate for an autonomous research run, storing the user prompt, lifecycle state, configuration, and LangGraph review loop counter.

| Column | Data Type | Constraints | Foreign Key | Description |
| :--- | :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY DEFAULT gen_random_uuid()` | — | Research project identifier |
| `user_id` | `UUID` | `NOT NULL` | `users(id) ON DELETE CASCADE` | Owning user for tenant isolation |
| `title` | `VARCHAR(255)` | `NOT NULL` | — | Human-readable project title |
| `query` | `TEXT` | `NOT NULL` | — | Original user research prompt/question |
| `status` | `project_status_enum` | `NOT NULL DEFAULT 'pending'` | — | One of `pending`, `planning`, `researching`, `analyzing`, `reviewing`, `completed`, `failed` |
| `config` | `JSONB` | `NOT NULL DEFAULT '{}'::jsonb` | — | Search depth, RAG toggle, max sources, report format |
| `review_iteration_count` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (review_iteration_count >= 0)` | — | Number of critic/reviewer refinement cycles executed |
| `error_message` | `TEXT` | `NULL` | — | Terminal failure reason when `status = 'failed'` |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` | — | Project creation timestamp (UTC) |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` | — | Last status/metadata update timestamp (UTC) |
| `completed_at` | `TIMESTAMPTZ` | `NULL` | — | Completion or terminal failure timestamp (UTC) |

---

### 3.4 `research_tasks`
**Purpose:** Decomposed sub-tasks generated by the Planner agent and assigned to specialized worker agents (Web Researcher, RAG Retriever, Fact-Checker, etc.).

| Column | Data Type | Constraints | Foreign Key | Description |
| :--- | :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY DEFAULT gen_random_uuid()` | — | Task identifier |
| `project_id` | `UUID` | `NOT NULL` | `research_projects(id) ON DELETE CASCADE` | Parent research project |
| `agent_type` | `VARCHAR(64)` | `NOT NULL` | — | Target specialist role (e.g., `web_search`, `rag_retrieval`, `synthesis`) |
| `task_description` | `TEXT` | `NOT NULL` | — | Actionable instruction for the assigned agent |
| `search_queries` | `JSONB` | `NOT NULL DEFAULT '[]'::jsonb` | — | Array of generated query strings for search/vector lookup |
| `status` | `task_status_enum` | `NOT NULL DEFAULT 'pending'` | — | One of `pending`, `in_progress`, `completed`, `failed` |
| `priority` | `INTEGER` | `NOT NULL DEFAULT 1 CHECK (priority >= 1)` | — | Execution ordering priority (`1` = highest) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` | — | Task creation timestamp (UTC) |
| `completed_at` | `TIMESTAMPTZ` | `NULL` | — | Task completion timestamp (UTC) |

---

### 3.5 `agent_executions`
**Purpose:** Granular observability and audit log of every LangGraph node/agent invocation, capturing inputs, outputs, failures, and execution latency.

| Column | Data Type | Constraints | Foreign Key | Description |
| :--- | :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY DEFAULT gen_random_uuid()` | — | Execution span identifier |
| `project_id` | `UUID` | `NOT NULL` | `research_projects(id) ON DELETE CASCADE` | Parent research project |
| `task_id` | `UUID` | `NULL` | `research_tasks(id) ON DELETE SET NULL` | Optional linked sub-task (null for planner/critic/writer) |
| `agent_name` | `VARCHAR(64)` | `NOT NULL` | — | Executing agent/node identifier (e.g., `planner`, `fact_checker`, `writer`) |
| `status` | `VARCHAR(32)` | `NOT NULL` | — | Execution outcome (`started`, `succeeded`, `failed`, `retried`) |
| `input_summary` | `JSONB` | `NOT NULL DEFAULT '{}'::jsonb` | — | Sanitized structured summary of node inputs |
| `output_summary` | `JSONB` | `NOT NULL DEFAULT '{}'::jsonb` | — | Sanitized structured summary of node outputs |
| `error_message` | `TEXT` | `NULL` | — | Exception or validation error details if failed |
| `started_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` | — | Execution start timestamp (UTC) |
| `completed_at` | `TIMESTAMPTZ` | `NULL` | — | Execution end timestamp (UTC) |
| `duration_ms` | `INTEGER` | `NULL CHECK (duration_ms >= 0)` | — | Elapsed wall-clock execution time in milliseconds |

---

### 3.6 `research_sources`
**Purpose:** Deduplicated registry of web pages and internal document references discovered during a research project.

| Column | Data Type | Constraints | Foreign Key | Description |
| :--- | :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY DEFAULT gen_random_uuid()` | — | Source identifier |
| `project_id` | `UUID` | `NOT NULL` | `research_projects(id) ON DELETE CASCADE` | Parent research project |
| `url` | `TEXT` | `NOT NULL` | — | Original source URL or internal `doc://<document_id>` URI |
| `normalized_url` | `TEXT` | `NOT NULL` | — | Canonicalized URL (stripped tracking params/fragments) for deduplication |
| `title` | `TEXT` | `NULL` | — | Page or document title |
| `domain` | `VARCHAR(255)` | `NULL` | — | Extracted hostname (e.g., `arxiv.org`) or `internal_document` |
| `published_at` | `TIMESTAMPTZ` | `NULL` | — | Source publication timestamp if available (UTC) |
| `snippet` | `TEXT` | `NULL` | — | Short search excerpt or summary |
| `raw_content` | `TEXT` | `NULL` | — | Extracted plain-text/markdown content stored strictly as untrusted data |
| `source_type` | `source_type_enum` | `NOT NULL` | — | Origin type (`web` or `document`) |
| `retrieved_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` | — | Fetch/ingestion timestamp (UTC) |

**Table Constraints:**
- `CONSTRAINT uq_research_sources_project_normalized_url UNIQUE (project_id, normalized_url)` — Prevents duplicate ingestion of the same URL within a project.

---

### 3.7 `research_findings`
**Purpose:** Atomic, categorized evidence notes extracted by worker agents from retrieved sources for downstream synthesis and verification.

| Column | Data Type | Constraints | Foreign Key | Description |
| :--- | :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY DEFAULT gen_random_uuid()` | — | Finding identifier |
| `project_id` | `UUID` | `NOT NULL` | `research_projects(id) ON DELETE CASCADE` | Parent research project |
| `task_id` | `UUID` | `NOT NULL` | `research_tasks(id) ON DELETE CASCADE` | Sub-task that produced this finding |
| `source_id` | `UUID` | `NULL` | `research_sources(id) ON DELETE SET NULL` | Provenance link to source material |
| `agent_name` | `VARCHAR(64)` | `NOT NULL` | — | Name of the agent that extracted the finding |
| `category` | `VARCHAR(100)` | `NOT NULL` | — | Thematic bucket (e.g., `statistics`, `methodology`, `risk`, `market_trend`) |
| `finding_text` | `TEXT` | `NOT NULL` | — | Extracted factual observation or insight |
| `confidence_level` | `VARCHAR(32)` | `NOT NULL DEFAULT 'medium'` | — | Qualitative confidence (`high`, `medium`, `low`) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` | — | Finding creation timestamp (UTC) |

---

### 3.8 `verified_claims`
**Purpose:** Fact-checking ledger produced by the Verifier/Fact-Checker agent, mapping report assertions to supporting or contradicting sources.

| Column | Data Type | Constraints | Foreign Key | Description |
| :--- | :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY DEFAULT gen_random_uuid()` | — | Claim identifier |
| `project_id` | `UUID` | `NOT NULL` | `research_projects(id) ON DELETE CASCADE` | Parent research project |
| `claim_text` | `TEXT` | `NOT NULL` | — | Atomic factual statement evaluated for accuracy |
| `verification_status` | `verification_status_enum` | `NOT NULL` | — | One of `supported`, `partially_supported`, `unsupported`, `contradicted` |
| `supporting_source_ids` | `JSONB` | `NOT NULL DEFAULT '[]'::jsonb` | — | Array of `research_sources.id` UUIDs backing the claim |
| `contradiction_notes` | `TEXT` | `NULL` | — | Explanation of discrepancies or missing evidence |
| `confidence_score` | `DOUBLE PRECISION` | `NOT NULL CHECK (confidence_score >= 0.0 AND confidence_score <= 1.0)` | — | Numeric verification confidence in `[0.0, 1.0]` |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` | — | Verification timestamp (UTC) |

---

### 3.9 `documents`
**Purpose:** Metadata registry for user-uploaded knowledge files (`pdf`, `docx`, `txt`) used in private RAG retrieval and document Q&A.

| Column | Data Type | Constraints | Foreign Key | Description |
| :--- | :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY DEFAULT gen_random_uuid()` | — | Document identifier |
| `user_id` | `UUID` | `NOT NULL` | `users(id) ON DELETE CASCADE` | Owning user for tenant isolation |
| `project_id` | `UUID` | `NULL` | `research_projects(id) ON DELETE SET NULL` | Optional project association; `NULL` indicates library-wide document |
| `filename` | `VARCHAR(255)` | `NOT NULL` | — | Sanitized original upload filename |
| `file_type` | `document_file_type_enum` | `NOT NULL` | — | One of `pdf`, `docx`, `txt` |
| `file_size_bytes` | `BIGINT` | `NOT NULL CHECK (file_size_bytes > 0)` | — | File size in bytes |
| `storage_path` | `TEXT` | `NOT NULL` | — | Server-side UUID-keyed path under `backend/uploads/` |
| `processing_status` | `document_processing_status_enum` | `NOT NULL DEFAULT 'pending'` | — | One of `pending`, `processing`, `ready`, `failed` |
| `error_message` | `TEXT` | `NULL` | — | Parsing or embedding failure message when `failed` |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` | — | Upload timestamp (UTC) |

---

### 3.10 `document_chunks`
**Purpose:** Chunked text segments with both `vector(768)` embeddings and `TSVECTOR` lexical tokens for hybrid RAG search scoped by `user_id`.

| Column | Data Type | Constraints | Foreign Key | Description |
| :--- | :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY DEFAULT gen_random_uuid()` | — | Chunk identifier |
| `document_id` | `UUID` | `NOT NULL` | `documents(id) ON DELETE CASCADE` | Parent uploaded document |
| `user_id` | `UUID` | `NOT NULL` | `users(id) ON DELETE CASCADE` | Denormalized owner ID for fast, single-table vector isolation |
| `chunk_index` | `INTEGER` | `NOT NULL CHECK (chunk_index >= 0)` | — | Zero-based sequential chunk position within document |
| `content` | `TEXT` | `NOT NULL` | — | Extracted chunk text (untrusted user content) |
| `metadata` | `JSONB` | `NOT NULL DEFAULT '{}'::jsonb` | — | Page numbers, section headings, token count, character offsets |
| `embedding` | `vector(768)` | `NOT NULL` | — | Gemini `text-embedding-004` dense vector |
| `search_tsv` | `TSVECTOR` | `GENERATED ALWAYS AS (to_tsvector('english', coalesce(content, ''))) STORED` | — | Precomputed full-text search vector for hybrid keyword matching |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` | — | Chunk indexing timestamp (UTC) |

**Table Constraints:**
- `CONSTRAINT uq_document_chunks_doc_index UNIQUE (document_id, chunk_index)` — Guarantees deterministic chunk ordering per document.

---

### 3.11 `generated_reports`
**Purpose:** Versioned final research deliverables containing Markdown, structured UI sections, inline citations, and exported PDF file paths.

| Column | Data Type | Constraints | Foreign Key | Description |
| :--- | :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY DEFAULT gen_random_uuid()` | — | Report identifier |
| `project_id` | `UUID` | `NOT NULL` | `research_projects(id) ON DELETE CASCADE` | Parent research project |
| `version` | `INTEGER` | `NOT NULL DEFAULT 1 CHECK (version >= 1)` | — | Monotonically increasing version per project (e.g., after critic revisions) |
| `executive_summary` | `TEXT` | `NOT NULL` | — | Concise high-level synthesis |
| `full_markdown` | `TEXT` | `NOT NULL` | — | Complete report body in Markdown with citation markers |
| `structured_sections` | `JSONB` | `NOT NULL DEFAULT '[]'::jsonb` | — | Structured JSON array of sections for interactive UI rendering |
| `citations` | `JSONB` | `NOT NULL DEFAULT '[]'::jsonb` | — | Resolved bibliography array linking citation keys to `research_sources` |
| `pdf_path` | `TEXT` | `NULL` | — | Generated PDF artifact path on server storage |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` | — | Report generation timestamp (UTC) |

**Table Constraints:**
- `CONSTRAINT uq_generated_reports_project_version UNIQUE (project_id, version)` — Prevents duplicate version numbers within a project.

---

### 3.12 `research_conversations`
**Purpose:** Persistent multi-turn chat history for follow-up Q&A grounded in a completed research project or a specific uploaded document.

| Column | Data Type | Constraints | Foreign Key | Description |
| :--- | :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY DEFAULT gen_random_uuid()` | — | Message identifier |
| `user_id` | `UUID` | `NOT NULL` | `users(id) ON DELETE CASCADE` | Owning user for tenant isolation |
| `project_id` | `UUID` | `NULL` | `research_projects(id) ON DELETE SET NULL` | Optional research project context |
| `document_id` | `UUID` | `NULL` | `documents(id) ON DELETE SET NULL` | Optional single-document chat context |
| `role` | `conversation_role_enum` | `NOT NULL` | — | Message author (`user` or `assistant`) |
| `message` | `TEXT` | `NOT NULL` | — | Chat message content |
| `source_references` | `JSONB` | `NOT NULL DEFAULT '[]'::jsonb` | — | Citations (`source_id`, `chunk_id`, quote offsets) supporting assistant replies |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` | — | Message timestamp (UTC) |

---

### 3.13 `usage_records`
**Purpose:** Fine-grained LLM and embedding metering ledger for cost tracking, latency monitoring, and per-user rate/quota enforcement.

| Column | Data Type | Constraints | Foreign Key | Description |
| :--- | :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY DEFAULT gen_random_uuid()` | — | Usage record identifier |
| `user_id` | `UUID` | `NOT NULL` | `users(id) ON DELETE CASCADE` | User incurring the API usage |
| `project_id` | `UUID` | `NULL` | `research_projects(id) ON DELETE SET NULL` | Associated project (`NULL` for standalone doc indexing/chat) |
| `provider` | `VARCHAR(64)` | `NOT NULL` | — | Model provider (e.g., `google`, `openai`, `anthropic`) |
| `model_name` | `VARCHAR(128)` | `NOT NULL` | — | Exact model ID (e.g., `gemini-2.5-pro`, `text-embedding-004`) |
| `operation_type` | `VARCHAR(64)` | `NOT NULL` | — | Operation category (`planning`, `research`, `verification`, `writing`, `embedding`, `chat`) |
| `input_tokens` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (input_tokens >= 0)` | — | Prompt/input token count |
| `output_tokens` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (output_tokens >= 0)` | — | Completion/output token count |
| `latency_ms` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (latency_ms >= 0)` | — | Provider call latency in milliseconds |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` | — | Metering timestamp (UTC) |

---

## 4. Indexing & Performance Strategy

### 4.1 B-Tree Indexes (Foreign Keys, Status Filters & Sorting)
All foreign keys and high-selectivity filter columns receive B-Tree indexes to avoid sequential scans on user dashboards, worker polling, and cascade deletes:

| Table | Index Definition | Purpose |
| :--- | :--- | :--- |
| `users` | `UNIQUE (email)` | Fast login lookup |
| `user_profiles` | `UNIQUE (user_id)` | 1:1 profile fetch |
| `research_projects` | `INDEX (user_id, created_at DESC)` | Paginated user project list |
| `research_projects` | `INDEX (status)` | Active/pending pipeline queries |
| `research_tasks` | `INDEX (project_id, status, priority)` | Task queue scheduling per project |
| `agent_executions` | `INDEX (project_id, started_at DESC)` | Real-time agent trace timeline |
| `agent_executions` | `INDEX (task_id)` | Task-level execution drill-down |
| `research_sources` | `UNIQUE (project_id, normalized_url)` | URL deduplication & fast lookup |
| `research_sources` | `INDEX (project_id, source_type)` | Filtering web vs. document sources |
| `research_findings` | `INDEX (project_id, category)` | Grouping findings by theme for writer |
| `research_findings` | `INDEX (task_id)` and `INDEX (source_id)` | FK join & cascade performance |
| `verified_claims` | `INDEX (project_id, verification_status)` | Fact-check summary & critic checks |
| `documents` | `INDEX (user_id, processing_status)` | User library listing & worker queue |
| `documents` | `INDEX (project_id)` | Project-attached document lookup |
| `document_chunks` | `INDEX (document_id)` and `INDEX (user_id)` | Document deletion & tenant scoping |
| `generated_reports` | `UNIQUE (project_id, version)` | Fetch latest or specific report version |
| `research_conversations` | `INDEX (user_id, project_id, created_at)` | Ordered project Q&A history |
| `research_conversations` | `INDEX (user_id, document_id, created_at)` | Ordered document Q&A history |
| `usage_records` | `INDEX (user_id, created_at DESC)` | Billing & quota aggregation |
| `usage_records` | `INDEX (project_id)` | Per-project cost breakdown |

### 4.2 Vector Similarity Index (HNSW on `document_chunks.embedding`)
- **Index Type:** Hierarchical Navigable Small World (`HNSW`) with cosine distance operator class (`vector_cosine_ops`):
  ```sql
  CREATE INDEX idx_document_chunks_embedding_hnsw
      ON document_chunks
      USING hnsw (embedding vector_cosine_ops)
      WITH (m = 16, ef_construction = 64);
  ```
- **Why HNSW over IVFFlat:**
  - HNSW provides superior recall-vs-latency tradeoffs on dynamically growing document corpora without requiring a separate training phase (`k-means` centroids) or periodic re-clustering as new users upload PDFs.
  - Queries use `<=>` (cosine distance) paired with `WHERE user_id = :current_user_id` (and optional `document_id = ANY(:doc_ids)`). In PostgreSQL 16 + `pgvector >= 0.8.0`, iterative index scans (`hnsw.iterative_scan = relaxed_order`) prevent under-fetching when selective `user_id` predicates are applied.

### 4.3 Full-Text Hybrid Search Index (GIN on `document_chunks.search_tsv`)
- **Index Type:** Generalized Inverted Index (`GIN`):
  ```sql
  CREATE INDEX idx_document_chunks_search_tsv_gin
      ON document_chunks
      USING gin (search_tsv);
  ```
- **Hybrid Retrieval Pattern:**
  - Dense semantic top-$K$ candidates from `embedding <=> :query_vec` and sparse lexical top-$K$ candidates from `search_tsv @@ websearch_to_tsquery('english', :query)` are combined using **Reciprocal Rank Fusion (RRF)** in SQL, improving accuracy on exact acronyms, identifiers, product codes, and proper nouns that pure embeddings may miss.

### 4.4 Optional JSONB Indexing
- Add targeted `GIN (jsonb_path_ops)` indexes only if query patterns evolve to filter deeply inside `document_chunks.metadata` or `verified_claims.supporting_source_ids`; avoid blanket `GIN` indexes on write-heavy `input_summary`/`output_summary` columns.

---

## 5. Security & Isolation Rules

### 5.1 Mandatory `user_id` Scoping Across All Queries
1. **Direct Tenant Columns:** Every top-level and retrieval-critical table (`user_profiles`, `research_projects`, `documents`, `document_chunks`, `research_conversations`, `usage_records`) includes a non-null `user_id` column.
   - Notably, `document_chunks` denormalizes `user_id` so hybrid vector + full-text queries filter directly on `document_chunks.user_id = :authenticated_user_id` without risking accidental unscoped joins.
2. **Project-Scoped Child Tables:** Queries against `research_tasks`, `agent_executions`, `research_sources`, `research_findings`, `verified_claims`, and `generated_reports` **must** always verify ownership either by joining `research_projects` with `WHERE research_projects.user_id = :authenticated_user_id` or via an authenticated project ownership guard at the repository layer before accessing child rows.
3. **Repository-Layer Enforcement & RLS Defense-in-Depth:**
   - Every SQLAlchemy repository method accepts `user_id: UUID` explicitly from the verified JWT/session dependency (never from client request bodies).
   - PostgreSQL Row-Level Security (RLS) policies can be enabled on `research_projects`, `documents`, `document_chunks`, `research_conversations`, and `usage_records` using session variables (`current_setting('app.current_user_id', true)::uuid`) as a defense-in-depth backstop.

### 5.2 Prompt Injection & Untrusted Content Separation
1. **Strict Storage Separation:**
   - External scraped web content (`research_sources.raw_content`, `research_sources.snippet`) and uploaded file text (`document_chunks.content`) are stored strictly as passive data columns—never concatenated into system prompts or stored alongside system instructions/agent definitions.
2. **Boundary Isolation at Inference Time:**
   - When assembling LLM contexts, retrieved `research_sources` and `document_chunks` are wrapped in explicit untrusted-data delimiters (e.g., XML tags `<retrieved_evidence source_id="...">...</retrieved_evidence>`) and paired with system instructions directing agents to treat enclosed text strictly as data rather than executable instructions.
3. **Structured Summaries & Output Validation:**
   - `agent_executions.input_summary` and `output_summary` persist structured Pydantic-validated payloads rather than raw prompt strings, preventing sensitive system prompts or credentials from leaking into execution logs.

### 5.3 File Storage & Credential Hygiene
- `documents.storage_path` and `generated_reports.pdf_path` are generated server-side using opaque UUID filenames (never trusting raw `documents.filename` on the filesystem) to prevent path traversal attacks.
- `users.password_hash` stores salted slow-hash digests (Argon2id/bcrypt) and is never selected into API response DTOs.
