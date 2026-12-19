# RootScope AI — Day 4
LangGraph, MCP, persistent checkpoints and human-in-the-loop.

## Copy these files into your existing backend directory
- day4_tools.py
- day4_workflow.py
- day4_api.py
- test_day4.py
- requirements-day4.txt
- demo_langgraph.py and demo_conditional_graph.py (optional learning demos)

Keep Day 1–3 files, configurations and tests unchanged. The files rely on
your existing build_evidence, SearchHit, retriever factory, investigator
and LLM factory interfaces documented in Day 2 and Day 3.

## Install in the existing virtual environment (PowerShell)

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-day4.txt
python -m pip check
```

## Register the router
Append these lines in main.py after get_logs is defined, alongside your
existing router registrations. Do not replace main.py.

```python
from day4_api import create_day4_router
app.include_router(create_day4_router(get_logs))
```

## Configure
Generate two *different* random tokens:
```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Append the two variables to your existing .env:
```env
ROOTSCOPE_DAY4_VIEW_TOKEN=<your first random token>
ROOTSCOPE_DAY4_APPROVER_TOKEN=<your second random token>
```
Keep your Groq/Qdrant configuration. Add day4_data/ to .gitignore.

## Run and test
```powershell
python demo_langgraph.py
python demo_conditional_graph.py
python -m pytest test_day4.py -v
python -m pytest -v
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```
Use http://127.0.0.1:8000/docs or an HTTP client.
Run your original 37-check live smoke test with its previously successful
command and arguments.

## API sequence
1. Create a Day 1 incident and ingest logs.
2. POST /incidents/{incident_id}/agent-runs using Authorization: Bearer
   <view-token>. JSON: {"request_id":"<UUID>","question":"DB_CONN_TIMEOUT"}.
3. GET /agent-runs/{run_id} using either valid local token.
4. If pending_interrupt is true, POST /agent-runs/{run_id}/decision using
   the approver token. JSON: {"decision_id":"<UUID>","approval_id":"<copy
   exact proposal.approval_id>","digest":"<copy exact proposal.digest>",
   "choice":"approve"} (or reject).
5. The resulting report must have remediation_executed=false.

## Verification and boundaries
The demo programs and six Day 4 cases passed in a test harness using real
LangGraph, SQLite checkpoints and MCP with compatible Day 2–3 test doubles.
The tests in this archive use your original backend modules and Day 3 test
fakes. Your actual Day 1–3 files and live test environment were not accessed.
Run all tests locally; this is a single-team, single-process development
implementation, not a deployed multi-tenant system. No actual remediation
is executed. Protect the local .env and evidence snapshots.
