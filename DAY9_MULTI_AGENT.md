# RootScope AI investigation guide

An incident belongs to one organization. FastAPI checks live user and incident access before opening evidence. A run freezes a redacted copy for reproducible review. Run IDs are bound to user, organization and request ID. Keep one backend worker because SQLite checkpoints and the run lock are local.

```mermaid
flowchart LR
  Browser --> Nginx --> FastAPI
  FastAPI --> PostgreSQL
  FastAPI --> Redis
  FastAPI --> LangGraph
  LangGraph --> SQLite
  LangGraph --> MCP --> Snapshot
  Snapshot --> HybridSearch --> LangGraph
  LangGraph --> Groq
```

```mermaid
sequenceDiagram
  participant U as Engineer
  participant G as Graph
  participant S as Specialists
  participant A as Reviewer
  U->>G: Start with question, mode and request ID
  G->>G: Verify scope and retrieve evidence
  G->>S: Delegate selected record IDs
  S-->>G: Findings, citations or limitations
  G->>G: Validate evidence and form proposal
  G-->>A: Interrupt with digest and expiry
  A->>G: Approve or reject exact proposal
  G-->>U: Persist decision and report
```

## Run locally

Install Docker with Compose. Start from the repository root. Preserve any existing backend/.env. For a new installation copy backend/.env.example to backend/.env and fill in a unique database password, a random JWT secret of at least 32 bytes, Groq model and key, and SMTP settings. Use HTTPS outside local development. Back up the database and mounted checkpoint directories before upgrading.

PowerShell for a fresh environment

```powershell
if (!(Test-Path backend/.env)) { Copy-Item backend/.env.example backend/.env }
```

Codespaces Bash for a fresh environment

```bash
test -f backend/.env || cp backend/.env.example backend/.env
```

Both shells after configuration

```sh
docker compose --env-file backend/.env build
docker compose --env-file backend/.env up -d postgres redis
docker compose --env-file backend/.env run --rm backend python -m alembic upgrade head
docker compose --env-file backend/.env up -d
docker compose --env-file backend/.env ps
```

Open http://127.0.0.1:8080 and check http://127.0.0.1:8000/health. Open Agent runs on a payment incident, choose Multi-agent and ask which evidence explains DB_CONN_TIMEOUT. The default single mode keeps the existing investigator. POST /incidents/{id}/agent-runs accepts request_id (UUID), question and mode (single or multi). Inspect GET /agent-runs/{run_id}. Submit approval_id, digest, decision_id and choice to POST /agent-runs/{run_id}/decision. Approval records a decision only. No infrastructure changes are executed.

## Implementation and limits

LangGraph sends selected tasks in parallel. RunState merges findings by list addition. Each specialist sees a host-filtered subset of the retrieved records. Knowledge uses the shared retrieval results. Specialists choose citations and cannot execute commands, SQL or independent MCP calls. Supervisor validation failure falls back to available scopes. The investigator reconciles findings against the original hits. A remediation model supplies read-only advice. The graph retries retrieval up to three times. A snapshot is capped at 96 documents and 256000 encoded bytes. The UI shows returned state, without a live event stream. No durable job scheduler or overall graph deadline is provided.

From backend run python -m pytest -q -rs in the configured Python environment. From frontend run npm ci, npm run build and npm test with Playwright Chromium available. The integration fixture in test_personal.py uses one synthetic payment incident and deterministic model doubles. This verifies routing, citations and access control. It cannot establish real model accuracy, faithfulness, coverage, latency, tool quality or cost. No live comparison benchmark has been performed.

## Release and rollback

Use matching backend and frontend image tags from one trusted main commit in the image fields of a separate compose.cloud.yaml. Preserve network, secrets, volumes and health checks. Pull both images before applying migrations. Publishing images does not deploy them. If the release fails, stop application traffic, restore the prior matching images and the pre-upgrade database and checkpoint backups. The new revisions are additive. Downgrading to 59a79829d46d drops account, budget and file tables and loses their records. Never run a destructive downgrade against the only copy.

## Interview questions

**Why recheck MCP IDs?** A tool response can include invented or foreign IDs. The host resolves each against the authorized snapshot.

**Why keep a single mode?** It gives a comparison on the same evidence and requires fewer provider requests.

**Why bind approval to a digest?** A reviewer must approve the plan they saw. Changing the proposed checks invalidates the old decision.

## Offline comparison

From backend run python compare_modes.py. Both requests used one identical labeled incident with a connection-pool error. Model, dense ranking, reranking and the read tool are deterministic test doubles. Timing covers the HTTP request through the first interrupt. The single request ran first and the multi request benefited from warm caches.

| Mode | Exact top cause | Recall at 5 | Valid citation IDs | Tool precision | Request ms | Provider tokens |
| --- | --- | --- | --- | --- | --- | --- |
| Single | 1/1 | 1/1 | yes | 1/1 | 195 | 0 |
| Multi | 1/1 | 1/1 | yes | 1/1 | 132 | 0 |

Exact match compares the first cause to the fixture label. Recall measures how many labeled IDs occur in the first five results. Tool precision counts matching tool events divided by all events. The single read tool was expected in both cases. ID validity checks existence only. Semantic faithfulness, live token costs, real retrieval ranking and performance differences remain unmeasured.

For GHCR, use ghcr.io/vishal2525/rootscope-backend and ghcr.io/vishal2525/rootscope-frontend with the same full commit SHA. Copy the service definitions from compose.yaml to compose.cloud.yaml, remove build sections and replace both image references. Use docker compose --env-file backend/.env -f compose.cloud.yaml pull before running the startup sequence with the same file flag. Confirm image availability and take backups first.
