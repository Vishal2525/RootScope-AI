"""RootScope AI Day 1-3 live HTTP smoke test.

Run this file in another terminal while the existing Uvicorn server is running.
It creates two new synthetic incidents in PostgreSQL. The default
run calls the real search and LLM endpoints through the server, using the
server's existing models and configuration. No API key is needed in this file.

Usage:
    python rootscope_smoke_test.py
    python rootscope_smoke_test.py --base-url http://127.0.0.1:8000
    python rootscope_smoke_test.py --skip-llm  # optional: skips live generation
"""
import argparse
import getpass
import os
import json
import sys
import time
from datetime import datetime, timedelta, timezone

import httpx


class SmokeTestError(RuntimeError):
    """Raise a clear error instead of silently accepting a bad response."""


def require(condition, message):
    if not condition:
        raise SmokeTestError(message)


class SmokeTest:
    def __init__(self, client):
        self.client = client
        self.passed = 0

    def call(self, name, method, path, expected, payload=None, json_response=True):
        """Send a real HTTP request and verify its status."""
        print(f"RUN  {name} ...", flush=True)
        started = time.perf_counter()
        kwargs = {"json": payload} if payload is not None else {}
        response = self.client.request(method, path, **kwargs)
        if response.status_code != expected:
            # RootScope returns sanitized provider errors; avoid dumping raw logs.
            detail = response.text[:400]
            raise SmokeTestError(
                f"{name}: expected HTTP {expected}, got HTTP "
                f"{response.status_code}. Response: {detail}"
            )
        data = response.json() if json_response else response.text
        self.passed += 1
        print(f"PASS HTTP {expected} | {time.perf_counter() - started:.2f}s | {name}")
        return data

    def verify(self, name, condition):
        """Verify the response content too, not just HTTP 200."""
        require(condition, name)
        self.passed += 1
        print(f"PASS {name}")


def run(t, skip_llm=False):
    # --------------------------------------------
    # DAY 1: Incident management and log ingestion
    # --------------------------------------------
    print("\n=== Startup and Day 1 ===")
    health = t.call("Health check", "GET", "/health", 200)
    t.verify("Health status is ok", health.get("status") == "ok")
    t.call("Swagger UI", "GET", "/docs", 200, json_response=False)
    schema = t.call("OpenAPI schema", "GET", "/openapi.json", 200)
    required_routes = {"/health": {"get"}, "/incidents": {"post"},
                       "/incidents/{incident_id}": {"get"},
                       "/incidents/{incident_id}/logs": {"post", "get"},
                       "/incidents/{incident_id}/logs/raw": {"post"},
                       "/incidents/{incident_id}/traces": {"get"},
                       "/incidents/{incident_id}/search": {"post"},
                       "/incidents/{incident_id}/investigate": {"post"},
                       "/incidents/{incident_id}/analysis": {"get"},
                       "/incidents/{incident_id}/evidence": {"get"}}
    t.verify("All 11 API operations exist",
             all(methods <= set(schema["paths"].get(path, {}))
                 for path, methods in required_routes.items()))

    # Creating a fresh incident automatically handles the required incident_id.
    created = t.call("Create test incident", "POST", "/incidents", 201, {
        "title": "RootScope smoke test: payment failure",
        "service": "payment-service",
        "severity": "high",
    })
    incident_id = created["id"]
    base = f"/incidents/{incident_id}"
    print("Test incident ID:", incident_id)
    t.verify("Unique incident ID was returned", bool(incident_id))
    t.verify("GET incident matches created incident",
             t.call("Get incident", "GET", base, 200) == created)

    # Use synthetic timestamps. Ingest out of chronological order deliberately.
    now = datetime.now(timezone.utc).replace(microsecond=0)
    def stamp(offset):
        return (now + timedelta(seconds=offset)).isoformat().replace("+00:00", "Z")

    error_log = t.call("Ingest raw payment error", "POST", base + "/logs/raw", 201, {
        "raw_log": f"{stamp(2)} ERROR payment-service DB_CONN_TIMEOUT",
        "trace_id": "T1",
    })
    warning_log = t.call("Ingest structured database warning", "POST", base + "/logs", 201, {
        "timestamp": stamp(1),
        "service": "database-service",
        "level": "WARN",
        "message": "Database connection pool exhausted",
        "trace_id": "T1",
    })
    info_log = t.call("Ingest raw payment request", "POST", base + "/logs/raw", 201, {
        "raw_log": f"{stamp(0)} INFO payment-service Payment request received",
        "trace_id": "T1",
    })
    auth_log = t.call("Ingest different trace", "POST", base + "/logs/raw", 201, {
        "raw_log": f"{stamp(3)} INFO auth-service JWT validated",
        "trace_id": "T2",
    })
    expected_ids = [info_log["id"], warning_log["id"], error_log["id"], auth_log["id"]]

    t.call("Reject invalid raw log", "POST", base + "/logs/raw", 422, {"raw_log": "BAD"})
    logs = t.call("Get incident timeline", "GET", base + "/logs", 200)
    t.verify("Four valid logs sorted chronologically; malformed log not stored",
             [log["id"] for log in logs] == expected_ids)
    traces = t.call("Get grouped traces", "GET", base + "/traces", 200)
    t.verify("T1 and T2 are isolated, T1 is ordered",
             set(traces) == {"T1", "T2"} and
             [log["id"] for log in traces["T1"]] == expected_ids[:3] and
             [log["id"] for log in traces["T2"]] == [auth_log["id"]])
    t.call("Unknown incident returns 404", "GET", "/incidents/nonexistent-smoke-test", 404)

    # --------------------------------------------
    # DAY 2: Real hybrid retrieval
    # --------------------------------------------
    print("\n=== Day 2: Hybrid RAG ===")
    query = {
        "query": "DB_CONN_TIMEOUT database connection pool",
        "top_k": 8,
        "candidate_k": 20,
        "rerank": True,
    }
    t.call("Reject blank query", "POST", base + "/search", 422, {"query": " "})
    search = t.call("Hybrid retrieval with reranking", "POST", base + "/search", 200, query)
    hits = search["results"]
    t.verify("Search response belongs to this incident", search["incident_id"] == incident_id)
    t.verify("Search returned evidence with BM25/vector/RRF/rerank fields",
             bool(hits) and all(
                 {"bm25_score", "vector_score", "rrf_score", "rerank_score"} <= set(h)
                 for h in hits
             ) and any(h["vector_score"] is not None for h in hits) and
             all(h["rerank_score"] is not None for h in hits))
    t.verify("Search found at least one observed log from this incident",
             any(h["source"] == "log" and h["metadata"]["log_id"] in expected_ids
                 for h in hits))
    t.verify("No foreign incident logs in search results",
             all(h["metadata"].get("incident_id") == incident_id
                 for h in hits if h["source"] == "log"))
    print("Retrieved evidence:")
    for hit in hits[:5]:
        print(f"  {hit['id']} | {hit['source']} | {hit['text'][:100]}")

    # --------------------------------------------
    # DAY 3: Real investigator
    # --------------------------------------------
    print("\n=== Day 3: Evidence-grounded investigation ===")
    if skip_llm:
        print("SKIP live LLM request (--skip-llm selected)")
    else:
        analysis = t.call("Generate investigation through configured LLM",
                          "POST", base + "/investigate", 200, query)
        t.verify("Configured model was invoked (model_id present)", bool(analysis.get("model_id")))
        t.verify("Analysis belongs to incident and has server-generated metadata",
                 analysis["incident_id"] == incident_id and bool(analysis["analysis_id"]) and
                 bool(analysis["prompt_version"]))
        evidence = analysis["evidence"]
        allowed = {item["id"] for item in evidence}
        observed = {item["id"] for item in evidence if item["source"] == "log"}
        t.verify("All supporting/counterevidence IDs are allowed; observed support required",
                 all(set(h["evidence_ids"] + h["counterevidence_ids"]) <= allowed
                     and bool(set(h["evidence_ids"]) & observed)
                     and not (set(h["evidence_ids"]) & set(h["counterevidence_ids"]))
                     for h in analysis["hypotheses"]))
        t.verify("Report status is valid and consistent",
                 (analysis["status"] == "needs_verification" and bool(analysis["hypotheses"]))
                 or (analysis["status"] == "insufficient_evidence" and
                     not analysis["hypotheses"] and bool(analysis["missing_evidence"])))
        latest = t.call("Read latest analysis", "GET", base + "/analysis", 200)
        snapshot = t.call("Read evidence snapshot", "GET", base + "/evidence", 200)
        t.verify("Stored report and evidence match investigation output",
                 latest == analysis and snapshot == evidence)
        print("\nInvestigation report:")
        print(json.dumps({k: analysis[k] for k in ("status", "model_id", "summary",
                           "hypotheses", "missing_evidence", "recommended_checks")},
                         indent=2, ensure_ascii=True))

    # Prove that no-evidence cases are controlled, not fabricated reports.
    empty = t.call("Create empty incident", "POST", "/incidents", 201, {
        "title": "RootScope smoke test: empty incident",
        "service": "payment-service",
        "severity": "low",
    })
    empty_base = "/incidents/" + empty["id"]
    abstain = t.call("Investigate without logs", "POST", empty_base + "/investigate", 200, query)
    t.verify("Empty incident abstains without LLM inference",
             abstain["status"] == "insufficient_evidence"
             and abstain["model_id"] is None and abstain["hypotheses"] == [])
    t.call("Reject investigation for missing incident", "POST",
           "/incidents/nonexistent-smoke-test/investigate", 404, query)
    print("\nTest incidents remain in PostgreSQL after restart.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--org", default=os.getenv("ROOTSCOPE_SMOKE_ORG", "rootscope"))
    parser.add_argument("--email", default=os.getenv("ROOTSCOPE_SMOKE_EMAIL", "engineer@example.com"))
    parser.add_argument("--timeout", type=float, default=180,
                        help="HTTP timeout in seconds; first model load can be slow")
    parser.add_argument("--skip-llm", action="store_true",
                        help="Skip actual generation (still checks search and abstention)")
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    started = time.perf_counter()
    with httpx.Client(base_url=args.base_url.rstrip("/"), timeout=args.timeout,
                      trust_env=False) as client:
        t = SmokeTest(client)
        try:
            t.call("Missing token rejected", "GET", "/incidents", 401)
            password = getpass.getpass(f"Password for {args.email} in {args.org}: ")
            # Do not print the login response or token.
            login = client.post("/auth/login", json={"organization_slug": args.org,
                                "email": args.email, "password": password})
            require(login.status_code == 200, f"Login failed: HTTP {login.status_code}")
            client.headers["Authorization"] = "Bearer " + login.json()["access_token"]
            print("PASS Login successful")
            t.call("Current user", "GET", "/auth/me", 200)
            run(t, args.skip_llm)
        except (SmokeTestError, httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            print(f"\nFAIL after {t.passed} checks: {exc}", file=sys.stderr)
            print("Check the Uvicorn terminal and share the sanitized error output.",
                  file=sys.stderr)
            return 1
        print(f"\nSUCCESS: {t.passed} checks passed in {time.perf_counter()-started:.2f}s.")
        if args.skip_llm:
            print("Live generation was skipped; run again without --skip-llm when ready.")
        else:
            print("Day 1, Day 2 and Day 3 live HTTP paths passed this smoke test.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
