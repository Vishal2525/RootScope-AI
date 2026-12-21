# RootScope AI — Day 6: connect the production-style backend

Vishal, these are changes to your uploaded Python source files, not a new project.
Install into your existing `backend` directory. All the Day 1–5 algorithms
remain in their original modules. The separate learning demos are still useful;
the actual app is now the one in `main.py`.

## 1. First principles: what problem are we solving?

Before Day 6, a Python dictionary held incidents/logs and another dictionary
held the latest LLM report. Restarting Uvicorn erased them. The Day 4 prototype
had shared demo tokens and agent runs without a durable organization owner.
The Day 6 demos taught the individual fixes. This integration applies those
fixes to the real FastAPI routes.

```text
Client -> login -> password verification (Argon2) -> signed JWT
                          |
Authenticated request ----+
           |
           v
    Verify JWT + load current user from PostgreSQL
           |
           v
     Role permission check
           |
           v
     Confirm organization owns the incident
           |
           +--> PostgreSQL (incidents, logs, investigations, approvals)
           +--> Redis (short-lived incident cache, rate counter)
           |
           +--> scoped evidence -> BM25 + Qdrant + RRF + reranker
                                      |
                                      v
                            grounded LLM investigation
                                      |
                            LangGraph read-only workflow
                                      |
                            MCP scoped snapshot tools
                                      |
                            Admin approval -> audit row
```

Think of PostgreSQL as the source of truth. Redis is a fast, temporary
accelerator and rate limiter. A cache hit is never permission to read an object.
The graph checkpoint preserves workflow state; an agent run is not an access token.

## 2. What to copy (Windows)

1. Stop Uvicorn (Ctrl+C).
2. Back up/commit your current source; don't commit secret files.
3. Extract the supplied ZIP. It contains **only changed or new files**. Copy its
   contents directly into your existing backend folder, replacing files with
   matching names. Do not delete your other source files.
4. Keep your existing `.env`, `.venv`, `migrations/`, `alembic.ini`, Day 5 JSON
   evaluation dataset, model requirements, and existing data. None of these are
   included in the patch. Do not replace your migration history.

From PowerShell in your backend directory:

```powershell
python -m pip install -r requirements-day6-integration.txt
python -m pytest -q
```

The normal tests create a disposable SQLite database with foreign keys enabled,
use test-only credentials and substitute deterministic embedding/LLM models.
They will not write to your RootScope PostgreSQL database or require a Groq
API key. The test harness can optionally target actual PostgreSQL/Redis
(see section 11).

## 3. Start your existing services

```powershell
docker info
docker ps -a
```

Your existing PostgreSQL container was named `rootscope-postgres`; if stopped:

```powershell
docker start rootscope-postgres
```

If Redis already exists, start its existing container; do not recreate it.
The default Redis URL in your code is `redis://127.0.0.1:6380/0`.
Only if you have no Redis container and port 6380 is free, create one:

```powershell
docker run -d --name rootscope-redis -p 127.0.0.1:6380:6379 redis:7
```

Check Redis using your actual container name:

```powershell
docker exec rootscope-redis redis-cli ping
```

Expected: PONG. A Redis outage causes login and rate-limited AI operations to
return 503 rather than silently disable abuse protection. The incident cache
alone falls back to PostgreSQL.

## 4. Secrets and configuration

Keep the PostgreSQL password you originally used in `docker run`. Generating
another value does not change the password stored in PostgreSQL. Ensure your
existing backend `.env` includes the following keys, with your actual saved
values (do not paste secrets in chat or commit them):

```dotenv
ROOTSCOPE_DB_PASSWORD=<your existing PostgreSQL password>
ROOTSCOPE_JWT_SECRET=<your existing long JWT secret>
ROOTSCOPE_REDIS_URL=redis://127.0.0.1:6380/0
```

Keep your existing LLM settings. The application explicitly loads the backend
.env before constructing the database, Redis and authentication configuration.
PowerShell environment variables take precedence over .env values.
The JWT secret must be at least 32 bytes. Do not regenerate it if already
saved unless you intend to invalidate existing access tokens.

Check connection without displaying credentials:

```powershell
python day6_db_check.py
```

## 5. Alembic migration — don't skip this

Your original schema already contained organizations, users, incidents,
investigations and approvals. The patch also needs incident_logs, agent_runs
and three nullable columns on approvals. It doesn't ship a revision with an
invented down_revision.

**Before upgrading:** make a backup of your local PostgreSQL data if it is
important. Inspect your migration state:

```powershell
python -m alembic current
python -m alembic heads
python -c "import db_models; from database import Base; print(sorted(Base.metadata.tables))"
```

Expected application metadata:

```text
['agent_runs', 'approvals', 'incident_logs', 'incidents', 'investigations', 'organizations', 'users']
```

If current and heads differ, inspect the existing pending revision(s)
first. Do not stamp, delete migrations, or reset the database. Apply any
already-written revision only after checking its upgrade() operations.

Your database also contains two SQL-learning tables, day6_demo_incidents
and day6_demo_organizations. Alembic may propose dropping unmanaged tables.
To exclude just these tables from autogeneration, add this function near
target_metadata in your existing migrations/env.py:

```python
def include_object(obj, name, type_, reflected, compare_to):
    if type_ == "table" and name in {
        "day6_demo_incidents",
        "day6_demo_organizations",
    }:
        return False
    return True
```

In the existing online context.configure(...) call, add
`include_object=include_object` while retaining its existing arguments.
If you already have an include_object callback, incorporate these two names
into it instead of replacing its logic.

When the database is at the existing head, generate the additive revision:

```powershell
python -m alembic revision --autogenerate -m "integrate day6 persistence and agent ownership"
```

Open the newly generated file inside migrations/versions. The upgrade should
create agent_runs, create incident_logs only if not already present, and add
run_id, decision_id, proposal_digest to approvals, plus indexes/unique/foreign
key constraints. There should be no drop-table or destructive column operations
on existing data. New approvals columns are nullable to preserve old approvals.
If you see unexpected operations, stop and inspect the migration before applying.

```powershell
python -m alembic upgrade head
python -m alembic current
docker exec -it rootscope-postgres psql -U rootscope -d rootscope
```

Inside psql (not PowerShell):

```sql
\dt
\d incident_logs
\d agent_runs
\d approvals
\q
```

You should see seven app tables, plus alembic_version and any retained demo tables.

## 6. Create local accounts

We deliberately do not expose unrestricted public sign-up or admin creation.
Use the trusted local CLI. Choose passwords at the hidden prompts.

```powershell
python create_local_user.py --org rootscope --name "RootScope Demo" --email admin@example.com --role admin
python create_local_user.py --org rootscope --email engineer@example.com --role engineer
python create_local_user.py --org rootscope --email viewer@example.com --role viewer
python create_local_user.py --org other-team --name "Other Team" --email admin@example.com --role admin
```

If a user already exists, the CLI stops without modifying it. Use your existing
credentials or another email. Never share these passwords.

| Operation | Viewer | Engineer | Admin |
|---|---|---|---|
| Incident/log/timeline reads, search, read reports | Yes | Yes | Yes |
| Create/edit incident, ingest logs | No | Yes | Yes |
| Start investigation/agent run | No | Yes | Yes |
| Approve/reject plan | No | No | Yes |
| Evaluation and organization-scoped metrics | No | No | Yes |

All protected operations are limited to the current user's organization.
The management permission reserved in permissions.py does not implement a
public user-management endpoint yet.

## 7. Start actual app and use Swagger

```powershell
python -m uvicorn main:app --reload
```

For now run only one Uvicorn worker. Open http://127.0.0.1:8000/docs in your
local browser. Use POST /auth/login:

```json
{
  "organization_slug": "rootscope",
  "email": "engineer@example.com",
  "password": "<your chosen password>"
}
```

Copy the access_token from the response into the Swagger Authorize dialog
(HTTPBearer expects just the token, not another Bearer prefix). JWT lasts
15 minutes. GET /auth/me returns identity, organization and current role,
never the password hash. All incident endpoints now require authentication.

POST /incidents:

```json
{
  "title": "Checkout failure",
  "service": "payment-service",
  "severity": "high",
  "description": "Payment requests timing out"
}
```

Copy the returned incident ID. POST /incidents/{incident_id}/logs/raw:

```json
{
  "raw_log": "2026-12-09T10:00:03Z ERROR payment-service DB_CONN_TIMEOUT",
  "trace_id": "T1"
}
```

GET /incidents/{incident_id}/logs returns stored rows. GET /incidents returns
just your organization's incidents. PATCH /incidents/{incident_id} accepts
a new description. GET /incidents/{incident_id}/traces groups by trace ID.

## 8. Where the AI is used (Day 2 and Day 3)

POST /incidents/{incident_id}/search:

```json
{"query":"Why are payment requests timing out?","top_k":5,"candidate_k":20,"rerank":true}
```

The repository selects logs using **organization_id AND incident_id**.
Only those logs become evidence. Your existing dense retriever creates a fresh
in-memory Qdrant collection from the authorized documents for that request.
BM25 and reranking also only see that corpus. Public reference runbooks are
shared deliberately. No global vector index is used; a durable shared index
would need both payload filters and secure collection management.

Send the same JSON to POST /incidents/{incident_id}/investigate as an engineer.
The grounded result is validated and stored in the investigations JSONB column
in PostgreSQL. GET /analysis and GET /evidence return the latest successful
investigation. Failed provider requests do not overwrite it.
Without logs, the existing investigator abstains without a provider call.

## 9. The agent and Human-in-the-Loop (Day 4)

Generate a unique request ID in PowerShell:

```powershell
[guid]::NewGuid().ToString()
```

POST /incidents/{incident_id}/agent-runs:

```json
{"request_id":"<generated UUID>","question":"Why is the payment service failing?"}
```

If the model yields enough grounded evidence, the workflow pauses with
status awaiting_review; otherwise it can return partial_result.

1. PostgreSQL creates agent_runs with the current organization, incident,
   requesting user, request ID and redacted question.
2. The checkpoint thread ID contains organization, incident and run ID.
3. MCP reads only a frozen, bounded, sanitized scope file created by the trusted
   API. The LLM cannot specify the file path.
4. The graph invokes read-only tools and validates returned evidence IDs.
5. LangGraph interrupts at the exact proposed plan and digest.
6. Log in as the **admin in the same organization**. GET /agent-runs/{run_id}.
7. Copy proposal.approval_id and proposal.digest.
8. Generate a new decision UUID. POST /agent-runs/{run_id}/decision:

```json
{
  "decision_id": "<new UUID>",
  "approval_id": "<proposal approval_id>",
  "digest": "<proposal digest>",
  "choice": "approve"
}
```

The API verifies admin role, ownership, pending interrupt, unchanged proposal
digest, and expiry. It resumes LangGraph and records the actual reviewing
user in the PostgreSQL approvals row. The same decision may be retried
idempotently by the same administrator. It is **not** an actual infrastructure
remediation command; remediation_executed remains false.

The old Day 4 shared tokens are not accepted by the integrated main app.
Existing prototype checkpoints are not adopted automatically because they
have no trustworthy tenant owner. New checkpoints and scope snapshots live
in backend/day6_data. Keep this directory private and backed up; do not
commit it. Do not run multiple workers against this local implementation.

## 10. Verify the behavior, not merely the code

### A. Persistence

1. Create incident + log, note the incident ID.
2. Stop Uvicorn, restart Uvicorn.
3. Log in again if needed and GET the same incident and logs.
4. Inspect PostgreSQL from psql:

```sql
SELECT id, title, organization_id FROM incidents ORDER BY created_at DESC LIMIT 5;
SELECT incident_id, level, message FROM incident_logs ORDER BY created_at DESC LIMIT 5;
SELECT incident_id, created_at FROM investigations ORDER BY created_at DESC LIMIT 5;
SELECT run_id, actor_id, decision FROM approvals ORDER BY created_at DESC LIMIT 5;
```

### B. Multi-tenancy

While logged in as the other-team admin, request the original incident or
agent run. Expected HTTP 404, even though the requester is an administrator
of another organization. As a viewer in the owning organization, POST
/incidents or /incidents/{incident_id}/investigate should produce 403 (use valid endpoint paths and bodies).

### C. Rate limiting / cache

Login is limited by identity (10 per minute) and client IP (30 per minute).
Search is 30 per minute per tenant/user; investigation and agent starts are
5 per minute each; reviews and evaluation 10 per minute each.
Redis atomically performs INCR and EXPIRE, and the API returns 429 and
Retry-After once the limit is exceeded. This is a fixed-window limiter,
not a sliding-window algorithm.

GET incident checks PostgreSQL for ownership and then reads
rootscope:incident:v1:{organization_id}:{incident_id}. A successful PATCH
commits PostgreSQL first, then invalidates the cached value. The 30-second TTL
bounds temporary staleness if invalidation fails or races with a read. Logs and
investigation results are not cached.

### D. Live smoke script

Keep Uvicorn running in one PowerShell. From another:

```powershell
python rootscope_smoke_test.py --org rootscope --email engineer@example.com --skip-llm
```

It prompts for the engineer password and authenticates without printing tokens.
It performs real retrieval; model weights must already be installed or
downloadable. Omit --skip-llm only when you want a real provider call.

## 11. Optional real database/Redis tests

Default tests are offline. To explicitly test PostgreSQL on your machine,
create a separate local test database **once** (skip if already created):

```powershell
docker exec rootscope-postgres createdb -U rootscope rootscope_test
$env:ROOTSCOPE_TEST_DATABASE_URL = python -c "from sqlalchemy.engine import make_url; from database import DATABASE_URL; print(make_url(DATABASE_URL).set(database='rootscope_test').render_as_string(hide_password=False))"
$env:ROOTSCOPE_TEST_REDIS_URL = "redis://127.0.0.1:6380/0"
python -m pytest -q test_day6_integration.py test_main.py test_search_api.py test_investigation.py
Remove-Item Env:ROOTSCOPE_TEST_DATABASE_URL, Env:ROOTSCOPE_TEST_REDIS_URL
```

The test harness only creates/drops a uniquely named disposable PostgreSQL
schema, never your actual app schema. The Redis test touches and deletes only
unique test keys. Do not print the test DB URL; it contains credentials.

## 12. Files and what to study in order

| Study | File(s) | Reason |
|---|---|---|
| 1 | database.py, db_models.py | Session lifecycle, relationships, composite foreign keys |
| 2 | repositories.py, tenant_scope.py | Mandatory tenant filtering before data access |
| 3 | auth_security.py, auth_api.py, permissions.py | Authentication vs authorization |
| 4 | cache.py, rate_limit.py | Cache-aside vs atomic abuse protection |
| 5 | day6_api.py | Connect real Day 1–3 endpoints |
| 6 | day6_agent_api.py, day4_workflow.py, day4_tools.py | Ownership, checkpoint, MCP, approval audit |
| 7 | day5_observability.py | Filter local metrics to the authenticated organization |
| 8 | test_day6_integration.py | Security regression tests |
| 9 | main.py | Single integrated app entry point |

## 13. Scope and remaining work

This is a local-development integration, not a full production security or
durability guarantee:

* The uploaded ZIP contained only Python files: no migration history, .env,
  custom requirements, or Day 5 evaluation JSON. Your existing files must stay.
* The original Day 5 dataset-specific tests skip only when that file is missing.
  The standalone evaluation demo and existing RAGAS/DeepEval/LangSmith adapters
  are preserved. Current API evaluation scores supplied cases and is not
  trusted proof of genuine production tool execution.
* Day 1–5 in-memory data and old unowned agent checkpoints are not migrated.
  All new app data is durable in PostgreSQL except the workflow checkpoints
  and evidence snapshots (local SQLite/files) and process-local metrics.
* The approval checkpoint and database audit are not one atomic transaction.
  Repeating the same valid decision can repair a failed audit commit; if the
  disk is lost, the workflow cannot be resumed. Production needs durable
  shared checkpoint storage, transactional/outbox handling, backups and monitoring.
* Tenant checks use application queries plus composite foreign keys, not
  PostgreSQL row-level security. A trusted database administrator still sees all rows.
* Login uses the observed transport client IP; configure trusted proxy handling
  before deployment. Refresh tokens, user management, TLS, secret manager,
  centralized logs, load control/pagination and distributed worker safety
  are not covered here. The health endpoint is liveness only.
* Legacy Day 2–5 demo routers remain for their individual tests; only the
  authenticated Day 6 routes are mounted by main.py. Do not publish demo apps.
* Local model code, real LLM credentials, Docker services and your migration
  history must be tested on your Windows machine. The source regression run completed with 74 passed, 6 skipped, and 5 passing subtests. Four skipped tests require your original Day 5 JSON dataset, one requires opt-in neural models, and one requires opt-in live Redis. Cloud test execution used
  Linux/Python 3.12 and an isolated SQLite database because PostgreSQL server
  sockets were blocked by the execution environment. PostgreSQL DDL was compiled.
* Add .env, .venv/, day6_data/, __pycache__/ and .pytest_cache/ to .gitignore.
  Keep .env values, raw sensitive logs, checkpoint snapshots and backups private.

Day 6 is complete only after your local migration, authenticated smoke test,
restart check, and cross-organization test pass.
