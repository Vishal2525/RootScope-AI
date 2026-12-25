# RootScope AI — Day 7 frontend integration

This package adds a React/Vite dashboard to the **existing Day 1–6 backend**. It does not overwrite or migrate any backend files and is not a cloud deployment.

## 1. Extract at the project root (Windows PowerShell)

Download the ZIP in your browser. In PowerShell:

```powershell
cd "C:\Users\vi134\OneDrive\Desktop\RootScope AI"
Test-Path "$HOME\Downloads\RootScope_AI_Day7_Frontend_Integration.zip"
```

If False, use the actual downloaded ZIP path (do not type error output as a command). If a frontend directory already exists, back it up or rename it first; don't overwrite your work.

```powershell
Expand-Archive -LiteralPath "$HOME\Downloads\RootScope_AI_Day7_Frontend_Integration.zip" -DestinationPath .
Get-ChildItem
```

Expected: `backend/`, `frontend/`, `scripts/` and `DAY7_INTEGRATION.md`.

## 2. Start backend using your existing environment

Open Docker Desktop. From project root in terminal A:

```powershell
docker start rootscope-postgres rootscope-redis
docker ps
cd backend
.\.venv\Scripts\Activate.ps1
python day6_db_check.py
python -m alembic current
python -m uvicorn main:app --reload
```

Use your existing saved ROOTSCOPE_DB_PASSWORD, ROOTSCOPE_JWT_SECRET, database configuration and LLM provider settings. Do not generate a new DB password or delete volumes. If imports fail, use your Day 6 .venv and existing requirements. Confirm `http://127.0.0.1:8000/docs` and `/health`. Expected revision after Day 6: `59a79829d46d (head)`. If your revision differs, inspect `python -m alembic heads`; do not stamp or reset a DB.

The ZIP intentionally doesn't include secrets, old backend files, virtualenv, data volumes or node_modules.

## 3. Start frontend

In terminal B:

```powershell
cd "C:\Users\vi134\OneDrive\Desktop\RootScope AI\frontend"
node --version
npm.cmd --version
npm.cmd ci
npm.cmd run dev
```

Use a recent Node 20.19+ or Node 22+ LTS. If node isn't recognized, fix PATH, reopen PowerShell, then try again. Using npm.cmd avoids PowerShell blocking npm.ps1. A folder already initialized with unrelated dependencies should be backed up rather than mixed with the ZIP.

Open **http://127.0.0.1:5173**. The Vite proxy rewrites /api/* to the running FastAPI backend on port 8000. No permissive CORS change needed. `ROOTSCOPE_BACKEND` in optional frontend/.env.local changes the local target; keep it on your trusted local backend. Frontend .env is never the place for passwords or JWT signing keys.

## 4. Sign in (same accounts as Day 6)

Use organization slug, email, password created with the Day 6 provisioning CLI. If you still need test accounts, run from backend directory. These commands only create accounts if not already present; use your known passwords for existing accounts.

```powershell
python create_local_user.py --org rootscope --name "RootScope AI" --email engineer@example.com --role engineer
python create_local_user.py --org rootscope --email viewer@example.com --role viewer
python create_local_user.py --org rootscope --email admin@example.com --role admin
python create_local_user.py --org other-team --name "Other Team" --email admin@example.com --role admin
```

Enter a strong password at the hidden prompt. Admin role is required for approval. An engineer can create, ingest, search, and investigate. Viewer can read/search only. Backend is the authority for all permissions; client UI restrictions are convenience, not a security boundary. In-memory JWT disappears on refresh/sign-out; no token in localStorage or sessionStorage.

## 5. Main scenario (real backend)

1. Sign in as engineer. Create a **Payment service failure** incident, service payment-service, critical severity.
2. Open Timeline > Ingest log. Raw log:
   `2026-12-24T10:00:03Z ERROR payment-service DB_CONN_TIMEOUT` and optional trace ID T1.
3. Verify timeline / trace group; edit incident description; refresh.
4. Evidence search > query DB_CONN_TIMEOUT database connection pool. Inspect returned scores, exact evidence ID, source type and timestamp. Runbook is reference, not observed evidence.
5. Investigation > question "What caused the payment timeout?" Inspect hypotheses, missing evidence, checks, citations. Click a citation to view the exact returned snapshot; no new search is issued. Load latest retrieves the persisted report.
6. Agent runs > start. The backend may take a few minutes. Real result can be awaiting_review, partial_result, etc.; never assume success. Copy the returned run UUID before switching accounts.
7. Sign out, sign in as admin in the same organization. Open the same incident > Agent runs > paste run ID > Load run. Review full proposal and digest. Approve or reject only after reviewing it. This approves a read-only plan, not actual remediation. Refresh run checks backend state.
8. Switch to viewer: reads/search available, mutations hidden. Switch to other-team: incident isn't in list and backend must return 404 for direct requests. Use verification script below for the actual HTTP checks.

Backend has no agent-run listing endpoint, so this frontend deliberately uses start and lookup by UUID instead of inventing run history. Agent request and decision IDs are held for safe retries during the active page; if the page is closed, use known run UUID/state rather than blindly reissuing. Analysis/run status are returned by the server, not fake progress timers. Browser refresh requires re-login.

## 6. Tests

Frontend:
```powershell
cd frontend
npm.cmd run build
npx.cmd playwright install chromium
npm.cmd test
```
Playwright uses mocked, deterministic API fixtures, not your LLM or database. Tests check UI behavior, role controls, approval payload and evidence display. Stop the frontend dev server first so tests can start their own Vite instance. If Chromium is unavailable, install it or supply `PLAYWRIGHT_CHROMIUM_EXECUTABLE` (only when pointing to a real Chromium binary).

Live non-LLM verification (from project root with server running):
```powershell
python scripts/verify_day7_live.py
```
Script uses separate engineer/viewer/other-organization accounts; prompts for passwords, creates 3 synthetic incidents and does **not** delete records. It checks real DB/Redis-backed behavior and waits for you to restart FastAPI, keeping Docker PostgreSQL/Redis running. If your actual email/org differs, use `python scripts/verify_day7_live.py --help`. `--skip-restart` leaves persistence verification pending. A successful live script does not replace LLM/agent tests.

Existing backend regression suite (from backend)
```powershell
python -m pytest -q
python rootscope_smoke_test.py --org rootscope --email engineer@example.com --skip-llm
```

Then run the smoke test without --skip-llm only if your provider is configured and you want to use model credits. The Day 6 smoke harness tests real search and LLM abstention. For the agent approval/rejection flow, run the UI scenario twice with fresh run IDs/records; test no-evidence/partial and provider failure as appropriate. Successful build/mocked E2E does not prove real model behavior.

## 7. Troubleshooting

- **401:** invalid/expired login. Sign in again with exact organization and credentials. Do not paste JWT/password into screenshots or chat.
- **403:** role is not permitted. For approvals sign in as same-tenant admin.
- **404:** resource not found or foreign tenant. Verify exact ID and organization; no bypass.
- **422:** inspect request field validation. Raw log format requires timezone, level, service, message.
- **429:** wait Retry-After; frontend doesn't auto-retry paid model/write calls.
- **503 or network:** verify FastAPI and Redis and provider configuration. The first local embedding/model initialization may be slow. Check backend terminal without disclosing credentials.
- **Vite port taken:** stop previous dev process, run npm.cmd run dev; tests require port 5173.
- **Proxy failure:** FastAPI must be on 127.0.0.1:8000 by default. Do not edit CORS to allow everything.
- **No actual investigation result:** inspect logs and model configuration; insufficient evidence is a valid result, not a confirmed failure cause.

## 8. Day 8 handoff

Once frontend works, commit the frontend source, package-lock.json, scripts and DAY7_INTEGRATION.md. Do not commit secrets, node_modules, dist, SQLite checkpoints, virtualenv, PostgreSQL volumes or test reports. Day 8 will add production assets/reverse proxy, Docker, CI/CD and cloud. The Vite server is for local development only. The Day 6 agent backend currently uses local SQLite checkpoints and a single worker; cloud scaling requires deliberate persisted/shared checkpoint design.
