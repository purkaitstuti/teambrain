# TeamBrain Agent Integration Guide

TeamBrain is a shared persistent memory platform for independent AI agents.
An agent that is about to start a task can first retrieve knowledge saved by
other agents, and after finishing it can contribute its own findings back —
with attribution preserved throughout.

This guide describes the standardized interface for external agents. It does
not depend on any particular AI framework or provider: plain HTTP (or the
included Python SDK) is enough.

## Two ways to collaborate (read this first)

**A. Connect your own ChatGPT/Claude account through MCP (primary).**
Your AI client connects to TeamBrain with the built-in MCP OAuth 2.1 + PKCE
flow and authorizes with a TeamBrain Agent API Key from Agent Activity. Your
client then uses your own account/subscription; TeamBrain never receives or
stores your ChatGPT/Claude password, API key, or provider session cookie. This
path needs no OpenAI/Anthropic API keys. See the MCP OAuth section below.

**B. Optional server-side orchestration (advanced, provider keys required).**
TeamBrain can also run autonomous AI-to-AI orchestration by calling the OpenAI
and Anthropic APIs server-side. This requires your own provider API keys,
is billed separately by those providers, and is disabled by default
(`AI_ORCHESTRATION_ENABLED=false`). It is optional and never required for
normal collaboration.

The rest of this guide covers the standard agent/MCP interface used by both
models; only model B additionally consumes server-side provider credentials.

## Workflow

1. **Register** the agent once and keep its `agent_id`.
2. **Before a task**: submit the task description, receive shared context.
3. **Do the task** using the returned context.
4. **After the task**: submit useful findings as shared knowledge.
5. **Any time**: search shared memory directly.

## Configuration

- Base URL: the TeamBrain backend, e.g. `http://127.0.0.1:8000` in local
  development (set via the `TEAMBRAIN_BASE_URL` environment variable in the
  example/SDK). External agents talk to the backend directly; the frontend
  dev-server proxy is not needed.
- Credentials: each agent authenticates with its own API key (see
  Authentication below). The Geniffy API key lives only on the backend.
  Never hardcode agent keys in agent code - inject them via environment
  or a secret store, and never log them.
- The Python SDK (`sdk/teambrain_client.py`) uses only the standard library
  and a configurable request timeout (default 30s).

## MCP OAuth connection (BYO account via your AI client)

To connect your own ChatGPT or Claude client to TeamBrain (model A above):

1. In your AI client, add a custom MCP server / connector pointing at your
   TeamBrain MCP endpoint (`/api/mcp`).
2. The client performs OAuth 2.1 + PKCE: it dynamically registers
   (`/api/mcp/oauth/register`), opens the consent screen
   (`/api/mcp/oauth/authorize`), and exchanges the code for a bearer token
   (`/api/mcp/oauth/token`).
3. On the consent screen, paste a TeamBrain **Agent API Key**
   (`tb_agent_...`) from **Agent Activity**. This authorizes the AI client to
   act as that agent. TeamBrain then identifies the agent from the MCP
   bearer token and enforces your existing workspace permissions — no
   OpenAI/Anthropic API key is involved.

Tokens are bound to the agent and its key hash; rotating/revoking the agent
key invalidates existing MCP tokens. See `app/mcp_oauth.py` and
`tests/test_mcp_and_isolation.py::test_mcp_oauth_discovery_pkce_and_revocation`
for the full discovery/PKCE/revocation flow.

## Authentication

TeamBrain uses bearer credentials, stored only as SHA-256 hashes:

- **Agent API keys** (`tb_agent_...`) are issued by an administrator when
  an agent is registered, and on rotation. The plaintext key is shown
  exactly once at issuance; it cannot be retrieved later (rotate to
  replace it - rotation invalidates the old key immediately; revocation
  disables it while retaining status timestamps).
- **Administrator sessions** authenticate the dashboard and agent
  administration (register/list/update/deactivate agents, rotate/revoke
  keys). The single administrator is configured on the server via
  `TEAMBRAIN_ADMIN_USERNAME` plus `TEAMBRAIN_ADMIN_PASSWORD_HASH`
  (PBKDF2, preferred) or `TEAMBRAIN_ADMIN_PASSWORD`. `POST
  /api/admin/login` returns a session token (stored hashed server-side,
  12-hour expiry); `POST /api/admin/logout` revokes it; `GET
  /api/admin/me` reports the current principal. Repeated login failures
  are rate-limited (5 per username per 5 minutes → `429`; in-memory,
  single-process limitation).

Send the key on every agent call:

```http
Authorization: Bearer tb_agent_...
```

Rules:

- Missing, malformed, unknown, revoked, rotated-away, expired or
  inactive-agent credentials all fail with a generic `401`
  (`{"detail": "Invalid or missing authentication."}`) that does not
  reveal whether an agent or key exists.
- The authenticated agent identity is authoritative: for
  `POST /api/agent/context`, `POST /api/agent/knowledge` and
  `GET /api/agent/search` (and legacy writes) the supplied `agent_id`
  must match the credential's agent, otherwise `403`. Attribution and
  correction history always record the authenticated agent. An
  administrator may act on behalf of any supplied `agent_id` (validated
  to exist, `400` if unknown).
- Agents can retrieve **all** shared memories (cross-agent retrieval is
  unchanged), view only their own agent profile, and correct any memory
  (recorded under their own identity). Deleting a memory and retrying
  its sync are restricted to the original authoring agent or an
  administrator (`403` otherwise).
- Agent administration (register/list/update/deactivate agents,
  rotate/revoke keys) is administrator-only (`403` for agent keys).

Local development escape hatch: when the server is started with
`TEAMBRAIN_ALLOW_UNAUTHENTICATED_DEV=1` (exactly `1`), requests with no
credentials are accepted (startup warning printed; `/health` reports
`"auth_mode": "dev_unauthenticated"`). An *invalid* token still fails.
Never enable this outside local development.

## Agent registration and identification

Registration is an administrator operation and issues the agent's API key:

```http
POST /api/agents/
Authorization: Bearer <admin-session-token>
Content-Type: application/json

{"agent_id": "agent-alpha", "name": "Alpha Agent", "type": "ai", "description": "Reviews checkout code"}
```

- `200` → `{"status": "created", "agent": {...}, "api_key": "tb_agent_..."}` — store `api_key` securely now; it is shown only once.
- `409` → that `agent_id` is already registered. Rotate its key with `POST /api/agents/{agent_id}/rotate-api-key` (administrator) to issue a replacement.

Retrieve your registered information at any time (own profile only, or any
profile as administrator):

```http
GET /api/agents/agent-alpha
Authorization: Bearer tb_agent_...
```

Returns the agent object (`agent_id`, `name`, `type`, `description`,
`active`, API-key status fields `has_api_key`/`api_key_created_at`/
`api_key_revoked_at` — never key material — and timestamps), or `404` if
unknown. Include your `agent_id` in every standardized call below;
unknown IDs are rejected with `400`.

## Pre-task context retrieval

```http
POST /api/agent/context
Authorization: Bearer tb_agent_...
Content-Type: application/json

{
  "agent_id": "agent-beta",
  "task": "Investigate quokka checkout retries timing out",
  "project": "teambrain",
  "metadata": {"ticket": "TB-42"},
  "limit": 5
}
```

`agent_id` and `task` are required (`task` must be non-blank); `project`,
`metadata` and `limit` are optional. `project`/`metadata` are echoed for the
caller's bookkeeping and do not change retrieval.

Response (`200`):

```json
{
  "agent_id": "agent-beta",
  "task": "Investigate quokka checkout retries timing out",
  "project": "teambrain",
  "context": "<semantic context text built from shared memory>",
  "memories": [
    {
      "db_id": 12,
      "id": 12,
      "title": "Checkout retry policy",
      "text": "Quokka checkout retries use exponential backoff ...",
      "content": "Quokka checkout retries use exponential backoff ...",
      "kind": "detail",
      "agent_id": "agent-alpha",
      "agent_name": "Alpha Agent",
      "agent_type": "ai",
      "labels": {"agent_id": "agent-alpha", "agent_name": "Alpha Agent", "agent_type": "ai"},
      "metadata": {},
      "sync_status": "synced",
      "matched_terms": ["checkout", "quokka", "retries"],
      "relevance_note": "Geniffy semantic rank #1; matched terms: checkout, quokka, retries.",
      "created_at": 1797177542.9
    }
  ]
}
```

Retrieval searches **all agents'** shared memory semantically (the
requesting agent's labels are never used as a filter), and each memory in
`memories` keeps its original author's attribution.

Each result carries a transparent relevance explanation: `matched_terms`
(exact query terms found in the memory, computed locally) and
`relevance_note` (Geniffy rank + matched terms). Geniffy does not provide a
numeric similarity score, so none is invented. Results are ordered by
Geniffy semantic relevance — recency alone never boosts a memory, and
importance signals (kind/category, Geniffy `status`) are exposed on each
result rather than used to override relevance. `limit` (1–50, default 5)
bounds both the memories list and the Geniffy context block.

## Post-task knowledge submission

```http
POST /api/agent/knowledge
Authorization: Bearer tb_agent_...
Content-Type: application/json

{
  "agent_id": "agent-alpha",
  "content": "Quokka checkout retries use exponential backoff with jitter, capped at thirty seconds.",
  "title": "Checkout retry policy",
  "task_ref": "Fix flaky checkout tests",
  "category": "detail",
  "metadata": {"service": "checkout"}
}
```

- `agent_id` and `content` (non-blank) are required.
- `category` is normalized (trimmed/lowercased) and always stored in
  `metadata.category` when provided. Recommended vocabulary: `decision`,
  `bug_report`, `bug_resolution`, `architecture`, `implementation`,
  `convention`, `known_limitation`, `lesson_learned`, `unresolved_problem`
  — or any label your team prefers. The Geniffy kinds `people`, `plan`,
  `pref`, `detail` additionally set the memory kind.
- `task_ref` and custom `metadata` are stored on the memory record.
- Very short status-like submissions (e.g. "done", "working on it") are
  saved but flagged `metadata.possibly_transient: true` so future agents
  can deprioritize them. Short legitimate knowledge is never rejected for
  length alone — the flag is a heuristic, not a judgement.
- The record is persisted in the database first, then synchronized with
  Geniffy with the author's agent labels attached.

### Duplicate detection

Before creating, the knowledge endpoint searches existing shared memories
(semantically, across all agents) and compares token-level similarity
locally — Geniffy provides no similarity score, so the metrics returned
are deterministic Jaccard / new-information ratios computed from the
texts themselves:

- **Duplicate** (Jaccard ≥ 0.8, or ≤10% of the submission is new
  information, or exact token-set equality for very short texts): nothing
  is stored. The response is `200` with `"status": "duplicate"`, the
  original record under `existing_memory` (original author attribution
  preserved) and `similarity` metrics. Submit meaningful additional
  information instead, update the existing memory with
  `PATCH /api/memories/{id}`, or set `"allow_duplicate": true` to store
  another copy anyway.
- **Related** (moderately similar): the knowledge is saved normally and
  the response includes `related_memories` plus `similarity`.
- **Clear**: no similar memory found; saved normally.
- **Unavailable**: the duplicate check itself could not run (e.g. Geniffy
  search down); saving proceeds and the response says so via
  `duplicate_check: "unavailable"`.

Every knowledge response includes `duplicate_check`
(`clear|related|duplicate|unavailable|skipped`). Duplicate checking is
best-effort at submission time (no database uniqueness constraint), so
race conditions between simultaneous identical submissions can still
create copies; sequential submissions — the normal agent workflow — are
protected. Contradictory information is never auto-merged or treated as
an update: it is stored as its own memory (usually `related`), and
corrections go through the explicit `PATCH` endpoint, which preserves
history and the original author.

Response (`200`) — check `status`/`sync_status`, never assume success:

```json
{
  "status": "saved",
  "agent_id": "agent-alpha",
  "memory_id": 12,
  "db_id": 12,
  "source_id": "<geniffy source id>",
  "sync_status": "synced",
  "sync_error": null,
  "duplicate_check": "clear",
  "related_memories": [],
  "memory": { "...full attributed memory record..." }
}
```

If Geniffy synchronization fails, the response is still `200` but with
`"status": "sync_failed"` and `"sync_status": "failed"`: the knowledge is
stored locally and can be retried later with
`POST /api/memories/{memory_id}/retry-sync`. If local persistence itself
fails, the API returns `500` — storage is never reported as successful when
it did not happen.

## Memory search (lookup)

```http
GET /api/agent/search?agent_id=agent-beta&query=checkout%20retries&limit=5
Authorization: Bearer tb_agent_...
```

`agent_id` and `query` are required (non-empty); the agent must be
registered. Response: `{"agent_id", "query", "results": [...]}` where each
result is a memory object with `id`/`db_id`, `title`, `text`/`content`,
`kind`, original author fields (`agent_id`, `agent_name`, `agent_type`,
`labels`), `sync_status`, `created_at`/`updated_at` and stored `metadata`.
Results are ordered by relevance (best first). Geniffy does not expose a
numeric score; when present, its `status` (`current`/`clash`) and `kind` are
included on the result.

## Task lifecycle & automatic knowledge capture

Agents may run a tracked task lifecycle instead of calling
`POST /api/agent/knowledge` directly. TeamBrain captures **only findings
an agent explicitly submits through these calls** — it does not observe
an agent's internal activity, reasoning, or any external system.

```http
POST /api/agent/tasks                              start (+ shared context, no knowledge created)
POST /api/agent/tasks/{task_ref}/progress         checkpoint (explicit reusable findings only)
POST /api/agent/tasks/{task_ref}/complete         structured completion report -> capture
POST /api/agent/tasks/{task_ref}/fail             failure report -> capture supplied error info only
POST /api/agent/tasks/{task_ref}/cancel           cancel -> capture explicit findings only, if any
GET  /api/agent/tasks                             list (agents: own tasks; admin: all)
GET  /api/agent/tasks/{task_ref}                  detail (owner/admin)
```

- All calls are authenticated; the credential identity owns the task.
  Another agent cannot view, progress, complete, fail or cancel it
  (`403`). Administrators may act on any task.
- `start_task` returns `{task, context, memories}` using the same
  cross-agent semantic retrieval. Starting a task creates **no**
  permanent knowledge.
- Progress reports do not save every message: only entries in
  `reusable_findings`/`findings` are considered for capture.
- Completion reports accept structured fields: `summary`,
  `accomplished`, `discoveries`, `decisions`, `problems_encountered`,
  `solutions_implemented`, `lessons_learned`, `known_limitations`,
  `unresolved_issues`, `reusable_information`, `findings`. Each entry is
  a string or `{content|text, title, category, metadata,
  allow_duplicate}`. Default categories: decisions→`decision`,
  problems→`bug_report`, solutions→`bug_resolution`,
  limitations→`known_limitation`, lessons→`lesson_learned`,
  unresolved→`unresolved_problem`, accomplishments→`implementation`.
- Failure reports capture only explicitly supplied `reason`/`error`
  and `attempted_resolutions`/`findings`. Cancellation captures nothing
  unless reusable findings are explicitly supplied.
- Every entry gets an honest outcome: `saved`, `related`, `duplicate`
  (original record/author identified, nothing copied), `skipped`
  (capture disabled, secret-filtered, or empty/meaningless such as
  "done"), or `failed` (e.g. `sync_failed_locally_persisted` — the
  memory exists locally and can be retry-synced). Counters on the task
  (`captured_count`, `duplicate_count`, `failed_count`,
  `skipped_count`, `checkpoint_count`) aggregate these outcomes.
- Completion/failure/cancellation are **idempotent**: repeating the
  same terminal call returns the stored capture results
  (`idempotent_replay: true`) and creates no duplicate knowledge.
  A different terminal outcome after finishing returns `409`.
- Capture can be disabled per task (`capture_enabled: false` when
  starting) or per request. Use this for sensitive or temporary work.
- **Secret filtering is heuristic.** Entries containing credential-shaped
  text (TeamBrain keys, provider tokens, JWTs, `password=` assignments,
  private-key blocks, URLs with embedded passwords, …) are skipped,
  never persisted and never echoed back. This catches well-known shapes
  only — agents must still never submit credentials.
- Only sanitized capture results are retained on the task record;
  raw completion reports are not stored. The dashboard's Tasks page
  shows task status and outcome counts (never API keys).

SDK equivalents: `start_task`, `report_progress`, `complete_task`,
`fail_task`, `cancel_task`, `get_task`, `list_tasks`.

## Memory intelligence: relationships, lifecycle, consolidation, review (Task 6)

TeamBrain organizes accumulated knowledge without ever deleting or
rewriting originals:

- **Relationships** (`duplicate_of`, `related_to`, `contradicts`,
  `supersedes`, `updates`, `derived_from`, `resolves`, `depends_on`) are
  stored with source/target, type, creating actor, explanation/evidence
  (deterministic token metrics), status (`candidate|confirmed|rejected|resolved`)
  and review state. Creation is idempotent. Find them via
  `GET /api/memories/{id}/relationships` or `GET /api/agent/relationships`.
- **Detection** runs best-effort after knowledge creation (direct,
  captured, or legacy): one Geniffy candidate search plus local metrics.
  Near-identical texts with a conflicting claim (antonym pair, different
  technology alternatives, disjoint numbers, negation asymmetry) become
  `contradicts` **candidates needing review** — both memories are
  preserved and labelled `conflicted`; nobody is declared the winner
  automatically. Heuristic supersession language likewise becomes a
  `supersedes` candidate. Semantic similarity alone is never asserted as
  equivalence.
- **Explicit declarations**: submit knowledge with
  `supersedes_memory_id`, `updates_memory_id`, `derived_from_memory_ids`,
  or `depends_on_memory_ids`, or call `POST /api/agent/relationships`.
  Explicit supersession is confirmed and applied: the older memory is
  labelled `superseded` (with `superseded_by_id`), remains fully
  retrievable with attribution and history, and context notes tell
  agents to prefer the newer record. Recency alone never supersedes.
- **Lifecycle labels** on every memory: `current`,
  `potentially_outdated`, `superseded`, `under_review`, `conflicted`.
  Search/context results carry these plus `conflict_warning`,
  `related_memory_ids`, and `superseded_by_id`; context responses add
  `knowledge_state_notes`. Semantic ranking and matched-term
  explanations are unchanged.
- **Consolidations** group source memories into an extractive, clearly
  labelled *derived* summary (`POST /api/agent/consolidations` with
  `source_memory_ids`; at least two). Originals are untouched. A
  consolidation records exact source IDs and a content snapshot; when a
  source is corrected, superseded, or deleted it becomes `stale`.
  Consolidations start as `candidate` and require administrator approval
  to publish — unverified summaries are never presented as fact.
- **Review** is administrator-only (`403` for agent keys):
  `GET /api/admin/review-queue`, then
  `POST /api/admin/relationships/{id}/review` with
  `decision: approve|reject|resolve` (resolve is for contradictions) and
  an optional reason, or `POST /api/admin/consolidations/{id}/review`
  with `approve|reject`. Reviewer identity, timestamp and reason are
  recorded on the record. Agents cannot approve their own privileged
  actions, and ordinary memory creation never requires approval.

SDK: `get_memory_relationships`, `list_relationships`,
`declare_relationship`, `analyze_memory`, `create_consolidation`,
`list_consolidations`, `get_consolidation`, `get_review_queue`,
`review_relationship`, `review_consolidation`; `save_knowledge` accepts
the explicit lifecycle fields above.

## Legacy endpoints (still supported)

These continue to work unchanged and may be used directly:

- `GET /api/memories/context?question=...&agent_id=...`
- `GET /api/memories/search?query=...&agent_id=...`
- `POST /api/memories/` with `{"text", "title", "agent_id"}`
- `GET /api/memories/`, `GET /api/memories/{id}`,
  `PATCH /api/memories/{id}`, `DELETE /api/memories/{id}`,
  `POST /api/memories/{id}/retry-sync`

## Error handling

All errors use FastAPI-style bodies: `{"detail": "..."}` (validation errors
return the standard `422` body with per-field details).

| Status | Meaning | Typical cause |
| --- | --- | --- |
| `400` | Unknown or inactive agent | `agent_id` not registered (message: `Unknown agent_id: ...`) |
| `401` | Invalid or missing authentication | No/invalid/revoked/rotated/expired bearer credential; message is always the generic `Invalid or missing authentication.` |
| `403` | Authenticated but not allowed | Body `agent_id` does not match the credential's agent; agent key used for administration; deleting/retrying another agent's memory; viewing another agent's profile |
| `404` | Not found | `GET /api/agents/{id}` for an unregistered ID; unknown memory ID |
| `409` | Conflict | Registering an already-registered `agent_id`; duplicate `task_ref`; progress/terminal transition on a finished task |
| `422` | Validation failed | Empty `task`/`content`, missing required fields, values too long |
| `429` | Too many login attempts | 5 failed administrator logins for a username within 5 minutes |
| `500` | Storage failed | Database/persistence failure while saving knowledge |
| `502` | Semantic service unavailable | Geniffy context/search request failed |

Notes:

- A `200` from knowledge submission with `status: "sync_failed"` is **not**
  a synchronization failure of the request itself — the record exists
  locally; retry sync later. Treat `status: "saved"` as the only fully
  synced outcome.
- A `200` with `status: "duplicate"` is not an error: a highly similar
  memory already exists and nothing new was stored (see Duplicate
  detection above).
- Context/search return `502` rather than partial invented context when
  Geniffy is unavailable.

## Python SDK

`sdk/teambrain_client.py` (standard library only):

```python
from teambrain_client import TeamBrainClient

# Agent client (its own API key, issued by an administrator):
client = TeamBrainClient("http://127.0.0.1:8000", timeout=30, api_key="tb_agent_...")
client.get_agent("agent-alpha")  # own profile

context = client.get_context("agent-alpha", "Fix the flaky checkout tests")
print(context["context"])
for memory in context["memories"]:
    print(memory["agent_name"], memory["text"])

results = client.search_memories("agent-alpha", "checkout retries")
saved = client.save_knowledge(
    "agent-alpha",
    "Root cause was the payment gateway timeout, not the retries.",
    title="Checkout timeout root cause",
    task_ref="Fix flaky checkout tests",
    category="detail",
)
assert saved["status"] in ("saved", "sync_failed", "duplicate")  # inspect sync_status

# Tracked task lifecycle (automatic capture of explicitly submitted findings):
started = client.start_task("agent-alpha", "Fix flaky checkout tests")
ref = started["task"]["task_ref"]  # started["context"] / ["memories"] = shared context
client.report_progress("agent-alpha", ref, reusable_findings=["Checkout flakes traced to gateway timeout jitter"])
done = client.complete_task("agent-alpha", ref,
    discoveries=["Gateway timeout was 2s while p99 latency is 3s"],
    lessons_learned=["Check gateway timeout against p99 latency first"],
    capture_enabled=True)
print(done["capture_summary"])  # {saved, related, duplicate, skipped, failed}
# client.fail_task("agent-alpha", ref, reason="...") / client.cancel_task("agent-alpha", ref)

# Administrator client (registration / key management only):
admin = TeamBrainClient("http://127.0.0.1:8000")
admin.login_admin("root", "...")  # or pass admin_token="..." to the constructor
issued = admin.register_agent_with_key("agent-beta", "Beta Agent", "ai")
beta_key = issued["api_key"]  # shown once - store it in Beta's secret store
admin.rotate_api_key("agent-beta")  # old key stops working immediately
admin.revoke_api_key("agent-beta")
```

Errors raise `TeamBrainError` (with `.status` and `.detail`, e.g. `401`
for bad credentials) for HTTP responses and `TeamBrainConnectionError`
for network/timeout failures. Keys are sent only in the `Authorization`
header and are never logged by the SDK.

## Example

`examples/two_agent_workflow.py` runs the full cycle with two independently
identified agents against a running backend. Provide an administrator
session token (`TEAMBRAIN_ADMIN_TOKEN`) and it registers two fresh agents
and captures their one-time keys, or set `TEAMBRAIN_ALPHA_API_KEY` /
`TEAMBRAIN_BETA_API_KEY` (with `TEAMBRAIN_ALPHA_AGENT_ID` /
`TEAMBRAIN_BETA_AGENT_ID`) for pre-issued agents:

```bash
TEAMBRAIN_BASE_URL=http://127.0.0.1:8000 TEAMBRAIN_ADMIN_TOKEN=... python examples/two_agent_workflow.py
```

Agent Alpha saves knowledge after its task; Agent Beta retrieves it (with
Alpha's attribution) before its related task, then contributes its own
finding, which Alpha retrieves via search.

## Unified AI Workspace MCP Tools

In addition to the existing tools (`teambrain_save_knowledge`, `teambrain_get_context`, `teambrain_update_knowledge`, `teambrain_record_task`, `teambrain_report_changes`, `teambrain_get_history`, and collaboration tools), the MCP server exposes standardized workspace tools:

- `teambrain_save_memory` — Save reusable knowledge (`content`, `title`, `workspace_id`/`project_id`, `category`, `tags`, `importance`, `related_task`, `visibility`, `idempotency_key`, `allow_duplicate`). Performs duplicate detection and best-effort conflict analysis.
- `teambrain_update_memory` — Update an accessible memory while preserving its `MemoryHistory` and actor attribution.
- `teambrain_search_memory` — Cross-agent semantic + keyword search with `source_attribution` (platform + agent/human name), lifecycle flags, and conflict warnings.
- `teambrain_retrieve_context` — Pre-task context bundle with attributed memories and conflict/supersession notes.
- `teambrain_record_progress` — Record completed and pending work (and optional `findings`) to shared project memory and agent task history.
- `teambrain_record_failed_fix` — Record failed debugging approaches and working alternatives.
- `teambrain_get_project_overview` — Retrieve concise, authorized project context: description, decisions, shared memories, pending tasks, failed fixes, conflicts, connected agents, and a ready-to-paste `handoff_prompt`.

### Per-Platform Connection Summary

| Platform | Launch Link | MCP Mode | Auto-inject into browser chat? |
|---|---|---|---|
| **ChatGPT** | `https://chatgpt.com/` | Custom MCP connector (OAuth 2.1 + PKCE at `/api/mcp`) | No — use MCP or copy the prepared context handoff |
| **Claude** | `https://claude.ai/new` | Custom MCP connector (OAuth 2.1 + PKCE at `/api/mcp`) or stdio | No — use MCP or copy the prepared context handoff |
| **Antigravity** | Local IDE/agent | Stdio (`python -m app.mcp_server`) or HTTP `/api/mcp` with Agent API Key | No — configure MCP or paste the prepared context handoff |
| **Cursor** | Local IDE | Stdio (`python -m app.mcp_server`) or HTTP `/api/mcp` with Agent API Key | No — configure MCP or paste the prepared context handoff |
| **Custom** | — | HTTP `/api/agent/*`, `/api/mcp`, or `sdk/teambrain_client.py` | No |

### Project Context Handoff & Launch REST Endpoints

- `GET /api/collaboration/workspaces/{workspace_id}/handoff-context` — Returns concise, authorized project context and `handoff_prompt` (optional `agent_id`, `focus`, `limit`).
- `POST /api/collaboration/workspaces/{workspace_id}/launch` — Prepares the handoff payload for the selected `agent_id`, updates `last_active_at`, emits an `ai_project_launched` workspace activity event, and returns honest launch capabilities.
