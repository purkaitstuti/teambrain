# TeamBrain Reliability Runbook (Task 8)

Operational guide for database reliability, Geniffy sync recovery, background
jobs, idempotency, health checks, logging, backup/restore, and PostgreSQL
deployment. Builds on Tasks 1–7; no behavior change to happy-path APIs.

## Architecture at a glance

- **Local DB is authoritative.** A memory is persisted locally first; Geniffy
  sync is asynchronous and recoverable. A Geniffy outage never loses a save:
  the row lands with `sync_status = failed` and a deduped background job
  (`geniffy_sync:memory:{id}`) retries with bounded attempts and backoff.
- **DB-backed job queue** (`background_jobs`, `app/services/job_service.py`):
  conditional-UPDATE claiming with leases (`claimed_by`, `lease_expires_at`;
  `SELECT … FOR UPDATE SKIP LOCKED` on PostgreSQL), so multiple workers are
  safe. Stale leases are reclaimed; attempts are capped with jittered backoff.
  Pending work survives backend restarts (it lives in the DB, not memory).
- **Worker** runs in-process from the FastAPI lifespan unless
  `TEAMBRAIN_DISABLE_JOB_WORKER=1`. Tunables: `TEAMBRAIN_JOB_POLL_SECONDS`
  (default 15), `TEAMBRAIN_SYNC_STALE_SECONDS` (default 120 — sweep that
  re-enqueues syncs for memories stuck non-synced). For multi-process
  deployments, disable the in-process worker and run `process_due_jobs()`
  from a dedicated worker process instead.
- **Idempotency** (`idempotency_keys`): clients may send `Idempotency-Key` on
  `POST /api/agent/knowledge`, workspace discussion post, and workspace
  member-add. Same key + same payload replays the stored response; same key +
  different payload → `409`. Keys are scoped to actor + endpoint.
- **Concurrency guards**: terminal task transitions, relationship/consolidation
  reviews, and membership adds claim exactly once via conditional updates;
  concurrent duplicates collapse to one effect.
- **Logging**: structured JSON to stdout (`app/observability.py`) with a
  correlation ID per request (honors inbound `X-Correlation-ID` /
  `X-Request-ID`, echoes `X-Correlation-ID`). Secrets (Bearer tokens, agent
  keys, passwords, PBKDF2 hashes, env secrets) are redacted before logging.
  Capture-side secret-shaped content is filtered before persistence and never
  echoed back.

## Health endpoints

| Endpoint | Auth | Semantics |
|---|---|---|
| `GET /health` | public | Backward-compatible summary (includes `database`, `auth_mode`) |
| `GET /health/live` | public | Liveness: process up (no dependency checks) |
| `GET /health/ready` | public | Readiness: `503` until DB checks pass |
| `GET /health/deps` | admin | Dependency detail (DB, Geniffy configured?) — no secrets exposed |

Container/orchestrator guidance: use `/health/live` for liveness probes and
`/health/ready` for readiness/traffic gating.

## Admin reliability surfaces

- `GET /api/admin/reliability` — DB status, job counts by status, sync counts,
  worker config.
- `GET /api/admin/jobs?status=…&limit=…&offset=…` — job list.
- `POST /api/admin/jobs/{id}/retry` — requeue a failed job.
- `POST /api/admin/sync/retry-failed` — enqueue sync jobs for all non-synced
  memories.
- Frontend: **Reliability** dashboard page (admin-gated) mirrors the above.
- SDK: `get_reliability()`, `list_jobs()`, `retry_job()`, `retry_failed_sync()`.

## Runbook: Geniffy outage

1. Saves keep returning `200` with `sync_status: failed` — data is safe locally.
2. Watch `GET /api/admin/reliability`: `pending` jobs grow; failed attempts
   back off automatically.
3. When Geniffy recovers, the worker drains the queue; each memory syncs
   exactly once (job dedupe key + `retry_sync` no-op when already synced).
4. If the worker is disabled/stuck: `POST /api/admin/sync/retry-failed`, or
   per-memory retry from the dashboard.

## Runbook: stuck/failed job

- Inspect via `GET /api/admin/jobs?status=failed`; `last_error` is redacted.
- `POST /api/admin/jobs/{id}/retry` resets it to pending.
- Jobs whose lease expired are reclaimed automatically on the next poll.
- A job that exhausts attempts stays `failed` for manual action — it is never
  silently dropped, and the underlying memory row remains intact locally.

## Backup & restore

SQLite (dev) — CLI wrappers around `app/services/backup_service.py`:

```powershell
python scripts/backup_db.py --source backend/teambrain_dev.db --dest backups/teambrain-2026-12-16.db
python scripts/restore_db.py --backup backups/teambrain-2026-12-16.db --target backend/restored.db
```

- Backup uses the SQLite online-backup API (safe while the server runs) and
  writes a `.meta.json` sidecar (table counts + Alembic version; no secrets).
- Restore refuses to overwrite an existing target (pass a fresh path), runs
  `PRAGMA integrity_check`, and verifies table counts against the sidecar.
- The restore CLI refuses to target the live dev DB path — restore to a new
  path, verify, then swap deliberately during downtime.
- Recommended: take a backup before every `alembic upgrade`.

PostgreSQL: `backup_postgres()` shells out to `pg_dump` (custom format) when
`pg_dump` is on PATH; otherwise use your provider's backup/snapshot tooling
(e.g. Neon snapshots/PITR). Restore with `pg_restore` into a fresh database,
then run the app smoke below.

## PostgreSQL deployment & verification

Config: set `DATABASE_URL` (env only; normalized to
`postgresql+psycopg://`). No credentials in code; pooler endpoints fine.

Verify a fresh PostgreSQL database end-to-end (done for Task 8 against a
disposable Neon PG 17 instance — Docker daemon was unavailable locally):

```powershell
$env:DATABASE_URL='postgresql://…'
# Run from backend/ (where alembic.ini lives):
alembic upgrade head    # from empty schema
alembic check           # expect: No new upgrade operations detected.
alembic downgrade -1    # sanity: downgrade/upgrade cycle
alembic upgrade head
```

Then start the app against it and smoke: `/health*`, admin login, agent
create, human register, workspace create + member add, discussion post,
workspace task + progress, `/api/admin/reliability`; restart the app and
confirm data persisted. Schema facts verified on PG: 22 tables, real FKs on
`memories` (`agent_id`, `human_user_id`, `workspace_id`, `superseded_by_id`),
JSONB columns, uniqueness constraints (idempotency scope+key+actor, workspace
memberships, dedupe keys).

Migration history note: revisions `2a157f5f83a1`, `45773470174b`,
`b4f923438227` were manually stamped on the dev DB during Task 7;
`b8c4d9e2f071` adds jobs/idempotency + real `memories` FKs, and
`c9e5f0a1b2d3` drops legacy stub indexes from `2a157f5f83a1`. Fresh installs
run the whole chain cleanly (see above).

## Tests

```powershell
$env:DATABASE_URL='sqlite:///D:/hackathons/teambrain/backend/teambrain_dev.db'
$env:TEAMBRAIN_DISABLE_JOB_WORKER='1'
python -m pytest backend/tests -q
```

`backend/tests/test_reliability.py` covers health split, job lifecycle
(fail→reschedule→complete, lease reclaim, dedupe enqueue), idempotency
replay/conflict, concurrent duplicates, and isolated backup/restore.
Mocked-suite results are reported separately from live Geniffy/PostgreSQL
results in the Task 8 report — do not conflate them.

## Known limitations

- In-process rate limiting and the in-process worker are single-process
  oriented (worker is safe multi-process via DB leases; login rate limiting
  is per-process memory).
- Secret filtering is heuristic (pattern-based), not a DLP guarantee.
- A Geniffy API key was previously committed to git history and must be
  rotated/revoked; `.env.example` must only ever contain placeholders.
- SQLite is for local dev; PostgreSQL is the production target.
