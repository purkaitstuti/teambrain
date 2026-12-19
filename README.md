# TeamBrain

**One Project. Multiple Agents. One Collective Memory.**

TeamBrain is an open-source shared intelligence and collaboration platform for human developers and AI coding agents (Cursor, Claude, ChatGPT, Codex, Windsurf, and custom agents). Instead of losing architectural decisions, debugging dead-ends, and project context across separate chat sessions and tools, TeamBrain gives every teammate and every connected AI model a single, permissioned, searchable memory layer powered by **Geniffy**.

---

## Table of Contents

- [What TeamBrain Solves](#what-teambrain-solves)
- [Core Features](#core-features)
- [How Geniffy Powers TeamBrain](#how-geniffy-powers-teambrain)
  - [1. Geniffy SDK & Memory Space (`geniffy_service.py`)](#1-geniffy-sdk--memory-space-geniffy_servicepy)
  - [2. Local Sync Ledger & Outage Resilience (`memory_service.py`)](#2-local-sync-ledger--outage-resilience-memory_servicepy)
  - [3. Cross-Agent Attribution & Workspace Isolation](#3-cross-agent-attribution--workspace-isolation)
  - [4. Semantic Search, Context Retrieval & Local Fallback](#4-semantic-search-context-retrieval--local-fallback)
  - [5. Memory Corrections, History & Lifecycle](#5-memory-corrections-history--lifecycle)
  - [6. Geniffy-Backed API Endpoints](#6-geniffy-backed-api-endpoints)
  - [7. Security & Key Isolation](#7-security--key-isolation)
- [Two Ways AI Models Collaborate](#two-ways-ai-models-collaborate)
- [Tech Stack](#tech-stack)
- [Project Structure](#project-structure)
- [Local Development](#local-development)
- [Deployment](#deployment)
- [Documentation](#documentation)

---

## What TeamBrain Solves

When multiple developers and AI coding assistants work on the same codebase:
- **Context is fragmented**: What Claude learns in one session is invisible to Cursor or ChatGPT in another.
- **Debugging repeats**: Teams hit the same failed fixes and dead-ends because those lessons live in ephemeral chat logs.
- **Architectural drift**: Decisions made across tools aren't captured in a shared, queryable source of truth.

TeamBrain acts as the shared project brain—using **Geniffy** as the primary semantic memory store for ingestion, search, and contextual synthesis, paired with a lightweight **FastAPI** application database (SQLite locally or PostgreSQL in production) for user auth, workspaces, RBAC, agent identities, tasks, and sync tracking.

---

## Core Features

- **Geniffy-Backed Shared Memory**: Semantic storage, search, context synthesis, correction history, and automatic source synchronization across humans and AI agents.
- **Project Workspaces & RBAC**: Multi-user workspaces with email/profile invitations, role-based access (`knowledge.read`, `knowledge.create`, `knowledge.update_own`, `knowledge.delete_own`), and `shared` vs `private` memory visibility.
- **Failed Fixes & Decision Tracking**: Capture debugging dead-ends, architectural decisions, and lifecycle states (`current`, superseded) so agents don't repeat past mistakes.
- **Cross-Agent Collaboration & Handoffs**: Project-level message feeds, structured AI handoffs, collaboration threads, and activity timelines.
- **MCP Server + OAuth 2.1 (PKCE)**: Connect ChatGPT, Claude, Cursor, and other MCP clients directly using per-user OAuth 2.1 + PKCE or per-agent API keys (SHA-256 hashed at rest).
- **Python Agent SDK (`sdk/`)**: Zero-external-dependency stdlib client (`sdk/teambrain_client.py`) for integrating custom scripts and agents.
- **Interactive React Dashboard**: Workspace overview, knowledge graph & connection graph visualizations, shared memory explorer, failed fixes log, tasks, agent management, and Google OAuth sign-in via Supabase.

---

## How Geniffy Powers TeamBrain

Geniffy is the semantic memory engine at the heart of TeamBrain. Rather than calling Geniffy directly from the frontend or from uncoordinated agents, TeamBrain wraps Geniffy inside a resilient backend architecture (`backend/app/services/geniffy_service.py`, `backend/app/services/memory_service.py`, and `backend/app/routes/geniffy.py`).

### 1. Geniffy SDK & Memory Space (`geniffy_service.py`)

`backend/app/services/geniffy_service.py` initializes a singleton `Geniffy` client (via `GENIFFY_API_KEY`) scoped to the **`teambrain_project`** memory space:

- `save_memory(text, title, agent_labels)` → calls `memory.memories.add(text, title=title, labels=agent_labels)` and waits for ingestion completion with `memory.sources.wait(source.id)`, returning `source_id` and `status: "learned"`.
- `search_memories(query, limit, agent_labels)` → runs semantic search on the Geniffy space (`space.search(...)`).
- `get_context(question, limit, agent_labels)` → retrieves synthesized context for a question (`space.context(...)`).
- `list_memories(kind, limit, cursor, agent_labels)` → paginates Geniffy memories (`people`, `plan`, `pref`, `detail`).
- `get_memory(memory_id)` → fetches a single Geniffy memory record and its history.
- `correct_memory(memory_id, text)` → marks the previous Geniffy memory as wrong and stores the corrected version.
- `delete_memory(memory_id)` → permanently deletes the memory from Geniffy.

### 2. Local Sync Ledger & Outage Resilience (`memory_service.py`)

**Geniffy is TeamBrain's primary semantic memory store**—every memory's semantic indexing, vector/context retrieval, and correction lifecycle lives in Geniffy (`teambrain_project` space). Alongside Geniffy, TeamBrain keeps a lightweight relational record in its app database as a **sync ledger, permission index, and outage buffer**:

1. **Record & enqueue**: `POST /api/memories/` records the memory metadata locally (`sync_status = "pending"`).
2. **Geniffy ingestion**: TeamBrain immediately sends the memory to Geniffy (`geniffy_service.save_memory(...)`), stores the returned `geniffy_id` and `geniffy_source_id`, and marks `sync_status = "synced"`.
3. **Automatic failure recovery**: If Geniffy is temporarily unreachable, the memory is **not lost**—TeamBrain retains it in the buffer with `sync_status = "failed"`, stores a sanitized `sync_error` (with `GENIFFY_API_KEY` redacted), and schedules a background retry job (`enqueue_memory_sync` in `job_service.py`) with exponential backoff until Geniffy receives it.
4. **Manual retry endpoint**: Users and agents can also re-trigger Geniffy sync anytime via `POST /api/memories/{memory_id}/retry-sync`.

### 3. Cross-Agent Attribution & Workspace Isolation

Geniffy and TeamBrain split responsibilities cleanly so multiple agents can collaborate safely:

- **Agent labels on write**: When an agent saves a memory, TeamBrain resolves the registered agent and passes `agent_labels` (`agent_id`, `agent_name`, `agent_type`) to Geniffy so every Geniffy source carries provenance metadata.
- **Cross-agent search without label lock-in**: In Geniffy, passing `labels` to a search call acts as a strict filter—meaning Agent B would not see memories saved by Agent A. To preserve **collective memory**, TeamBrain deliberately queries Geniffy *without* requester `agent_labels`, then enriches each hit locally with platform attribution (e.g., `Cursor · Personal Cursor` or `Human · Alice`) and filters results by:
  - **Workspace membership** (`workspace_id` and `knowledge.read` permission)
  - **Memory visibility** (`shared` vs `private`)
- **Geniffy-to-local backfill**: If a memory ID exists in Geniffy but is not yet in TeamBrain's local database, `_resolve_or_backfill` fetches it from Geniffy and backfills a synced local record (`backfilled_from_geniffy: true`) so permissions, attribution, and history stay consistent.

### 4. Semantic Search, Context Retrieval & Local Fallback

- **Semantic ranking + transparent explanations**: `GET /api/memories/search` enriches Geniffy's ranked results with local metadata and attaches a deterministic `relevance_note` explaining whether each hit matched exact non-stopword query terms or was a pure Geniffy semantic match.
- **Combined context synthesis**: `GET /api/memories/context` returns both Geniffy's synthesized `context` answer and the supporting `memories` plus `knowledge_state_notes` from `relationship_service`.
- **Outage fallback**: When `allow_local_fallback=True` (used in context retrieval), if Geniffy fails or has pending/failed records not yet indexed remotely, TeamBrain supplements results using `_local_keyword_candidates(...)` so newly captured local memories remain discoverable even during an upstream outage.

### 5. Memory Corrections, History & Lifecycle

- **Audited corrections**: Calling `PATCH /api/memories/{memory_id}` updates the memory in Geniffy via `geniffy_service.correct_memory`, updates the local record, and appends an entry to `MemoryHistory` (`previous_content`, `new_content`, `actor_agent_id`, timestamp).
- **Protected deletions**: `DELETE /api/memories/{memory_id}` checks workspace permissions and author/agent-owner/admin rights before deleting in Geniffy (`geniffy_service.delete_memory`) and soft-deleting locally.

### 6. Geniffy-Backed API Endpoints

Mounted at `/api/memories` via `backend/app/routes/geniffy.py`:

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/api/memories/` | Save memory locally and sync to Geniffy (`teambrain_project` space) |
| `GET` | `/api/memories/search` | Semantic search via Geniffy, enriched with local attribution & RBAC |
| `GET` | `/api/memories/context` | Synthesized Geniffy context + supporting memories + relationship notes |
| `GET` | `/api/memories/` | Paginated memory listing with filters (`kind`, `agent_id`, `sync_status`, `workspace_id`) |
| `GET` | `/api/memories/{memory_id}` | Fetch single memory detail + `MemoryHistory` (with Geniffy backfill support) |
| `PATCH` | `/api/memories/{memory_id}` | Correct memory in Geniffy and record revision history |
| `DELETE` | `/api/memories/{memory_id}` | Delete memory in Geniffy and locally (author/owner/admin gated) |
| `POST` | `/api/memories/{memory_id}/retry-sync` | Retry Geniffy sync for `failed`/`pending` memories |

### 7. Security & Key Isolation

`GENIFFY_API_KEY` lives **exclusively on the FastAPI backend**. The React frontend, MCP clients, and external Python SDK agents never receive or handle Geniffy credentials—they authenticate with TeamBrain (Supabase-backed human JWTs, MCP OAuth 2.1 tokens, or SHA-256-hashed agent API keys), and the backend brokers all Geniffy requests.

---

## Two Ways AI Models Collaborate

TeamBrain supports two collaboration models:

1. **Bring-Your-Own AI Client via MCP (Primary, no provider API keys needed)**
   Connect ChatGPT, Claude, or Cursor to TeamBrain using the built-in **MCP OAuth 2.1 + PKCE** flow (`mcp_oauth.py` / `mcp_server.py`) or per-agent API keys. Your AI client uses your own account/subscription while TeamBrain mediates shared Geniffy memory, messages, and handoffs.
2. **Optional Server-Side Orchestration (Advanced)**
   TeamBrain can also run autonomous AI-to-AI orchestration turns via OpenAI/Anthropic APIs (`orchestration.py`). This is disabled by default (`AI_ORCHESTRATION_ENABLED=false`) and only runs when you configure `OPENAI_API_KEY` / `ANTHROPIC_API_KEY`.

See [docs/architecture.md](docs/architecture.md) for more details.

---

## Tech Stack

- **Frontend**: React 18, Vite 6, Lucide Icons, Supabase JS (`@supabase/supabase-js`)
- **Backend**: FastAPI, SQLAlchemy 2, Alembic, Psycopg 3, Pydantic, PyJWT
- **Memory Engine (Primary Knowledge Store)**: Geniffy Python SDK (`geniffy==0.7.0`)
- **App Database (Auth, Workspaces, Tasks & Sync Ledger)**: SQLite (local dev) or PostgreSQL (production via `DATABASE_URL`)
- **Authentication**: Supabase Google OAuth (humans), MCP OAuth 2.1 + PKCE, hashed per-agent API keys, Admin session auth
- **Agent SDK**: Stdlib-only Python client (`sdk/teambrain_client.py`)

---

## Project Structure

```text
teambrain/
├── backend/
│   ├── alembic/                 # Database migrations
│   ├── app/
│   │   ├── db/                  # SQLAlchemy engine & session (NullPool support for serverless)
│   │   ├── models/              # Memory, MemoryHistory, Workspace, Agent, OAuth, Jobs, etc.
│   │   ├── repositories/        # Data access layer
│   │   ├── routes/              # FastAPI routers (geniffy.py, workspaces, collaboration, mcp, etc.)
│   │   ├── services/            # geniffy_service.py, memory_service.py, job_service.py, etc.
│   │   ├── main.py              # FastAPI entrypoint & CORS/router setup
│   │   ├── mcp_server.py        # MCP server endpoints
│   │   └── mcp_oauth.py         # MCP OAuth 2.1 + PKCE flow
│   ├── tests/                   # Backend pytest suite
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── components/          # AppSidebar, LandingPage, GoogleLogin, Graphs, Modals
│   │   ├── services/            # api.js, supabase.js, supabaseAuth.js
│   │   ├── styles/              # design-system.css
│   │   └── App.jsx
│   └── vite.config.js           # Dev proxy (/api, /health -> 127.0.0.1:8000)
├── sdk/
│   └── teambrain_client.py      # Stdlib-only Python SDK for external agents
├── examples/
│   └── two_agent_workflow.py    # End-to-end two-agent collaboration example
├── docs/                        # architecture.md, agent-integration.md, reliability.md
├── vercel.json                  # Multi-service Vercel config (frontend + FastAPI backend)
└── render.yaml                  # Render backend service spec
```

---

## Local Development

### Prerequisites

- Node.js 18+
- Python 3.12+
- A Geniffy API key (`GENIFFY_API_KEY`)
- A Supabase project (for Google OAuth login and/or PostgreSQL)

### 1. Configure Environment Variables

Copy `.env.example` to `.env` in the repository root and fill in your values:

```env
DATABASE_URL=sqlite:///./teambrain.db
VITE_SUPABASE_URL=https://your-project-id.supabase.co
VITE_SUPABASE_PUBLISHABLE_KEY=your_supabase_publishable_key
SUPABASE_URL=https://your-project-id.supabase.co
FRONTEND_URL=http://localhost:5173
GENIFFY_API_KEY=your_geniffy_api_key
TEAMBRAIN_ADMIN_USERNAME=admin
TEAMBRAIN_ADMIN_PASSWORD=your_admin_password
```

### 2. Start the Backend

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate  |  macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

### 3. Start the Frontend

From the repository root:

```bash
npm install
npm run dev
```

The Vite dev server starts at `http://localhost:5173` and proxies `/api` and `/health` requests to `http://127.0.0.1:8000`.

---

## Deployment

### Vercel (Frontend + FastAPI Backend)

The root [`vercel.json`](vercel.json) deploys both the Vite frontend and the FastAPI backend as Vercel Services under one domain:
- `/api/(.*)`, `/health(.*)`, and `/.well-known/(.*)` route to the `backend` FastAPI service.
- All other routes serve the `frontend` SPA.

When deploying to production, point `DATABASE_URL` to a PostgreSQL database (for auth, workspaces, and sync metadata) and set `GENIFFY_API_KEY` for Geniffy memory storage; run `alembic upgrade head` against the database before serving traffic.

### Render (Optional Standalone Backend)

[`render.yaml`](render.yaml) defines `teambrain-backend` with automatic `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT`.

---

## Documentation

- [Architecture Overview](docs/architecture.md)
- [Agent Integration Guide](docs/agent-integration.md)
- [Reliability & Sync Recovery](docs/reliability.md)
- [Two-Agent Workflow Example](examples/two_agent_workflow.py)
