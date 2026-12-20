# RootScope AI — Day 5 implementation
## Goal
Add observability, deterministic evaluation, optional RAGAS/DeepEval/LangSmith,
reliability and guardrails without replacing Day 1–4. No deployment.

### 1. Copy the files

Extract the ZIP directly into your existing backend folder (all files are flat). Keep your main.py, Day 2 evaluation.py and Day 4 graph unchanged. If you extracted the earlier package into backend and accidentally overwrote an existing module, restore that module from your last working Git commit before proceeding. Do not delete old generic-named modules blindly.

From your existing PowerShell terminal:

```powershell
cd "C:\Users\vi134\OneDrive\Desktop\RootScope AI\backend"
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-day5.txt
python -m unittest -v test_day5
python -m day5_demo
```

The 14 tests use only synthetic data and no Groq, Qdrant, LangSmith or MCP
server. The demo has 2 useful logs out of 3; precision@3 = 0.6667;
recall@3 = 1.0. The answer contains a deliberately unsupported CPU claim.
Valid citation IDs do NOT prove that the claim is supported.

### 2. Enable the local FastAPI endpoints

At the end of your existing main.py, AFTER all current routers:

```python
from day5_api import install_day5

install_day5(app)
```

Run your existing uvicorn command:

```powershell
python -m uvicorn main:app --reload
```

Open http://127.0.0.1:8000/docs. POST /day5/evaluate takes the JSON from
day5_evaluation_dataset.json. It scores already captured observations;
it does not invoke your investigation or trust client-submitted values as
operational proof. GET /day5/metrics returns recent process-local aggregates.
These are development endpoints and require real authentication/authorization,
rate limits and persistence before public exposure.

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/day5/evaluate -ContentType "application/json" -InFile day5_evaluation_dataset.json
Invoke-RestMethod -Uri http://127.0.0.1:8000/day5/metrics
```

### 3. Instrument the real existing functions

Wrap the actual retrieval, reranker, Groq and MCP read-only execution calls
inside a top-level investigation span. Example **pseudocode**, not replacement
functions; adapt names/signatures to your actual code:

```python
from day5_observability import span

with span("investigation"):
    with span("retrieval"):
        evidence = existing_retrieval(...)
    with span("llm_generation"):
        report = existing_llm_call(...)
    with span("validation"):
        existing_validation(report, evidence)
```

The span IDs describe parent-child relationships. Use stable operation names,
never include user input in the operation name. Metrics are bounded (1000
recent spans), not persistent. Nested async operations inherit context variables.
Instrument worker/process boundaries separately if you add distributed execution.

### 4. Reliability and security integration

Wrap only a read-only/idempotent Groq call. Configure the existing SDK with a
transport timeout and max_retries=0 to avoid multiplying attempts. Example
for a direct Groq SDK call (adapt to your actual llm_client.py):

```python
from groq import RateLimitError, APIConnectionError, APITimeoutError
from day5_reliability import retry_read

result = retry_read(
    lambda: client.chat.completions.create(**request_kwargs),
    retryable=(RateLimitError, APIConnectionError, APITimeoutError),
)
```

Retry only temporary errors. Respect provider Retry-After and a total request
deadline when adding production traffic. Use timeout_read for async MCP
reads with transport-level timeouts. NEVER automatically retry write/action
tools (restart, delete, deploy) unless idempotency is guaranteed.
investigate_with_fallback wraps a primary and optional fallback read with a
partial evidence-only result if both fail. Preserve existing validated response
schema; do not silently pass a partial result off as a confirmed diagnosis.

At the point where you assemble the LLM prompt, treat retrieval text strictly
as untrusted evidence; safe_context redacts common token patterns but is not
comprehensive DLP. suspicious is a warning heuristic, not a security boundary.
Use existing structured output and citation validation from Day 3.
For MCP execution, use Day 4's server-owned approval checks. authorize_tool is a
supplementary check, not a replacement: tool scope, arguments, expiry and
single-use execution must be atomically enforced by your existing server.
The helper does not consume approval. Never accept LLM-generated approvals.

### 5. RAGAS and DeepEval (optional evaluation, not live request path)

Use a separate Python 3.12 virtual environment if optional packages do not
support your existing Python 3.14 environment. Avoid upgrading your working
Day 1–4 dependencies. Run the following in the backend folder:

```powershell
py -3.12 -m venv .venv-eval
.\.venv-eval\Scripts\Activate.ps1
python -m pip install -r requirements-day5.txt ragas openai deepeval langsmith python-dotenv
```

The RAGAS adapter targets the 0.4-style collections API. It uses Groq's
OpenAI-compatible endpoint. Your judge model must support the structured
outputs expected by RAGAS's adapter. Set the following in the shell (never
commit keys), or your existing local .env:

```powershell
$env:GROQ_API_KEY = "<your existing Groq key>"
$env:ROOTSCOPE_JUDGE_MODEL = "<a compatible model ID available in your Groq account>"
python -m day5_demo --ragas
python -m day5_demo --deepeval
```

RAGAS scores faithfulness, context precision (rank-aware), and context recall
(reference-claim coverage). These are not the same as deterministic precision
and recall over document IDs. Optional answer relevance uses a local embedding
model; enable only if desired:

```powershell
python -m pip install sentence-transformers
$env:ROOTSCOPE_EVAL_RELEVANCE = "true"
python -m day5_demo --ragas
```

DeepEval's ToolCorrectnessMetric uses exact name matching on captured actual
tool calls vs expected calls. The deterministic policy checks independently
evaluate server-recorded authorization; a metric is NOT an enforcement layer.
No fabricated external scores: external adapters require installed dependencies
and a valid configured model, and have not been live-run in this environment.

Only use synthetic or specifically approved and thoroughly redacted data with
external evaluators. The regex redactor is not a guarantee of privacy.
Do not submit actual company logs to external services without permission.

### 6. LangSmith

By default all traces stay local. To send only summary metrics to your LangSmith
project, not raw logs or prompt/output content:

```powershell
$env:LANGSMITH_TRACING = "false"
$env:LANGSMITH_API_KEY = "<your LangSmith API key>"
$env:LANGSMITH_PROJECT = "RootScope-AI"
$env:ROOTSCOPE_LANGSMITH_EXPORT = "true"
python -m day5_demo --langsmith
```

The optional export sends aggregate metrics, not the complete nested trace tree.
Do not globally enable automatic content tracing for sensitive incident logs.

### 7. Move from fixture to real regression testing

The included JSON is an example of a synthetic run. Keep expected case labels
human-authored and stable. Replace the actual block with the output captured
from a real run: ordered retrieved evidence IDs and texts, the generated report,
actual citation IDs, and actual tool execution events from the trusted executor.
Do not fill these from expected output. Actual IDs must correspond to known
fixture IDs (use stable fixture mapping if your storage creates random UUIDs).

```powershell
python -m day5_demo --case real_run.json --ragas --deepeval
```

Run the same labeled cases before and after changing prompts or retrieval.
Require no unauthorized tool executions and no approval bypasses; judge quality
scores are measurements, not absolute proof. Compare each case and aggregate
scores only after sufficient representative cases. Include insufficient evidence,
injection attempts and service failure cases.

## Verified scope
14 offline tests executed successfully in Python 3.12. The real Day 4 graph and
current local backend were not available; the module package is additive and
integration snippets use placeholder function names where necessary. The actual
Groq/RAGAS/DeepEval/LangSmith calls have not been live-tested.

## Official references
- RAGAS Faithfulness: https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/faithfulness/
- RAGAS Context Precision: https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/context_precision/
- RAGAS migration: https://docs.ragas.io/en/stable/howtos/migrations/migrate_from_v03_to_v04/
- DeepEval tool correctness: https://deepeval.com/docs/metrics-tool-correctness
