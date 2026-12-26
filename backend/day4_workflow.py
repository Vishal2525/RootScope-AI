"""Day 4 orchestration with Day 5 node-level observability."""
import hashlib
import json
from dataclasses import asdict
from functools import wraps
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal, Annotated
from operator import add
from langgraph.types import Send
import specialists
from uuid import UUID, uuid5, NAMESPACE_URL
from typing_extensions import TypedDict, NotRequired

from langgraph.graph import StateGraph, START, END
from langgraph.types import interrupt
from evidence import EvidenceDocument, build_evidence
from retrieval import SearchHit
from investigator import investigate, redact
from llm_client import (InvalidModelOutput, ProviderFailure,
                        ProviderTimeout, ProviderConfigurationError)
from day4_tools import collect_ids, ToolFailure

# DAY 5: Metadata-only spans. Never include prompts, IDs or secrets in names.
from day5_observability import span

MAX_ATTEMPTS = 3
MAX_DOCUMENTS = 96
MAX_SNAPSHOT_BYTES = 256_000


def now():
    return datetime.now(timezone.utc)


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True,
                      separators=(",", ":"))


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def scope_path(root: Path, run_id: str):
    # UUID validation prevents path traversal.
    return root / (str(UUID(run_id)) + ".json")


def save_scope(root, run_id, incident_id, logs, organization_id=None):
    """Freeze an authorized evidence snapshot before graph execution."""
    root.mkdir(parents=True, exist_ok=True)
    docs = []
    for doc in build_evidence(logs):
        if doc.source not in ("log", "runbook"):
            continue
        if doc.source == "log" and str(
            doc.metadata.get("incident_id")
        ) != incident_id:
            continue
        if doc.source == "log" and organization_id is not None and doc.metadata.get("organization_id") != organization_id:
            raise ValueError("Organization scope mismatch")
        # Reuse Day 3 redaction; still not a complete DLP policy.
        record = asdict(doc)
        record["text"] = redact(doc.text)
        record["metadata"] = {
            k: redact(str(v)) if v is not None else None
            for k, v in doc.metadata.items()
        }
        docs.append(record)
    # Explicit rejection instead of silently losing evidence.
    if len(docs) > MAX_DOCUMENTS:
        raise ValueError("Scope too large; narrow incident input")
    data = canonical({"incident_id": incident_id, "organization_id": organization_id, "documents": docs})
    if len(data.encode()) > MAX_SNAPSHOT_BYTES:
        raise ValueError("Evidence snapshot too large")
    path = scope_path(root, run_id)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(data, encoding="utf-8")
    tmp.replace(path)


def load_docs(root, state):
    path = scope_path(root, state["run_id"])
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload["incident_id"] != state["incident_id"]:
        raise ValueError("Scope mismatch")
    if payload.get("organization_id") != state.get("organization_id"):
        raise ValueError("Organization scope mismatch")
    docs = payload["documents"]
    for d in docs:
        if d["source"] == "log" and (
            d["metadata"].get("incident_id") != state["incident_id"] or
            (state.get("organization_id") is not None and
             d["metadata"].get("organization_id") != state["organization_id"])
        ):
            raise ValueError("Document scope mismatch")
    return {d["id"]: EvidenceDocument(**d) for d in docs}


class RunState(TypedDict):
    mode: NotRequired[str]
    assignments: NotRequired[dict]
    supervisor_status: NotRequired[str]
    findings: Annotated[list[dict], add]
    run_id: str
    organization_id: NotRequired[str]
    incident_id: str
    question: str
    requested_by: str
    attempts: int
    status: str
    # Only references and scores in the retrieval state.
    hits: list[dict]
    ledger: list[dict]
    tool_error: NotRequired[bool]
    analysis: NotRequired[dict | None]
    proposal: NotRequired[dict]
    decision: NotRequired[dict]
    report: NotRequired[dict]


def traced_node(name):
    """Trace an ordinary graph node; approval interrupt is handled separately."""
    def decorate(fn):
        @wraps(fn)
        def wrapped(state):
            with span(name):
                return fn(state)
        return wrapped
    return decorate


def make_graph(checkpointer, root, retriever_factory, llm_factory,
               tool_reader=collect_ids):

    @traced_node("agent_node_gather")
    def gather(state):
        # Confirm snapshot exists and belongs to this incident.
        load_docs(root, state)
        return {"status": "running"}

    @traced_node("agent_node_retrieve")
    def retrieve(state):
        attempt = state["attempts"] + 1
        # Later searches broaden the original question with missing evidence.
        previous = state.get("analysis") or {}
        missing = previous.get("missing_evidence", [])
        query = redact(" ".join([state["question"], *missing]))[:500]
        calls = []
        try:
            path = scope_path(root, state["run_id"])
            # A raised ToolFailure marks the MCP child span as failed.
            with span("agent_mcp_read"):
                ids, calls = tool_reader(path, state["incident_id"], query)
            with span("agent_snapshot_load"):
                by_id = load_docs(root, state)
            # Reject fabricated IDs, and independently recheck scope.
            with span("agent_mcp_scope_validation"):
                if any(i not in by_id for i in ids):
                    raise ToolFailure([*calls, {
                        "tool": "host_validation", "result": "error"
                    }])
                candidates = [by_id[i] for i in ids if (
                    by_id[i].source == "runbook" or
                    (by_id[i].source == "log" and
                     by_id[i].metadata.get("incident_id") ==
                     state["incident_id"])
                )]
            if candidates:
                with span("agent_retriever_initialization"):
                    retriever = retriever_factory()
                with span("agent_hybrid_search"):
                    hits = retriever.search(
                        query, candidates, top_k=min(5 * attempt, 15),
                        candidate_k=30, rerank=True
                    )
            else:
                hits = []
            # Deduplicate by stable evidence ID; retain earlier observations.
            merged = {h["id"]: h for h in state["hits"]}
            for hit in hits:
                merged[hit.document.id] = {
                    "id": hit.document.id,
                    "bm25_score": hit.bm25_score,
                    "vector_score": hit.vector_score,
                    "rrf_score": hit.rrf_score,
                    "rerank_score": hit.rerank_score
                }
            # Preserve actual tool-reader events; do not infer authorization
            # from success or add fabricated tool calls.
            return {
                "attempts": attempt, "tool_error": False,
                "hits": list(merged.values()),
                "ledger": state["ledger"] + [
                    {**c, "attempt": attempt} for c in calls
                ]
            }
        except ToolFailure as exc:
            calls = exc.ledger
        except Exception:
            # Never put exception text or credentials into a report.
            calls = [*calls, {"tool": "retrieval", "result": "error"}]
        return {
            "attempts": attempt, "tool_error": True,
            "ledger": state["ledger"] + [
                {**c, "attempt": attempt} for c in calls
            ]
        }

    @traced_node("agent_node_analyze")
    def analyze(state):
        if state["tool_error"]:
            return {}  # Skip model inference when retrieval failed.
        by_id = load_docs(root, state)
        hits = [SearchHit(
            document=by_id[item["id"]],
            **{k: v for k, v in item.items() if k != "id"}
        ) for item in state["hits"]]
        try:
            with span("agent_investigator_call"):
                question = state["question"]
                if state.get("mode") == "multi":
                    current = [f for f in state["findings"] if f["attempt"] == state["attempts"]]
                    question += " Reconcile conflicting observations against original evidence. " + canonical(current)
                result = investigate(
                    state["incident_id"], question,
                    hits, llm_factory
                )
            # Bounded, sanitized Day 3 evidence snapshot belongs to report.
            return {"analysis": result.model_dump(mode="json")}
        except (InvalidModelOutput, ProviderFailure, ProviderTimeout,
                ProviderConfigurationError):
            return {"analysis": None, "tool_error": True,
                    "ledger": state["ledger"] + [{
                        "tool": "day3_investigator",
                        "result": "error",
                        "attempt": state["attempts"]
                    }]}

    def supervisor(state):
        by_id = load_docs(root, state)
        docs = [by_id[h["id"]] for h in state["hits"]]
        tasks, status = specialists.supervise(llm_factory, state["question"], docs)
        return {"assignments": tasks, "supervisor_status": status}

    def delegate(state):
        return [Send("specialist", {**state, "role": role})
                for role in state["assignments"]] or "analyze"

    def specialist(state):
        by_id = load_docs(root, state)
        role = state["role"]
        docs = {key: by_id[key].text for key in state["assignments"][role]}
        finding = specialists.consult(llm_factory, role, state["question"], docs)
        return {"findings": [dict(finding, attempt=state["attempts"])]}

    @traced_node("agent_route")
    def route(state) -> Literal["retrieve", "propose", "partial"]:
        if (not state["tool_error"] and
                (state.get("analysis") or {}).get("status") ==
                "needs_verification"):
            return "propose"
        if state["attempts"] < MAX_ATTEMPTS:
            return "retrieve"
        return "partial"

    @traced_node("agent_node_propose")
    def propose(state):
        a = state["analysis"]
        plan = {
            "hypotheses": a["hypotheses"],
            "read_only_checks": a["recommended_checks"],
            "missing_evidence": a["missing_evidence"],
            "risk": a["risk_level"]
        }
        if state.get("mode") == "multi":
            plan["specialist_advice"] = specialists.remediation(llm_factory, a)
        # Approval is for the plan as a document; not for executing tools.
        proposal = {
            "approval_id": str(uuid5(NAMESPACE_URL, state["run_id"])),
            "plan": plan,
            "digest": digest(plan),
            "expires_at": (now() + timedelta(hours=1)).isoformat()
        }
        return {"proposal": proposal, "status": "awaiting_review"}

    def approval(state):
        proposal = state["proposal"]
        # No external side effects before interrupt; node re-enters on resume.
        decision = interrupt(proposal)
        # interrupt() deliberately remains OUTSIDE a span: its first invocation
        # suspends the node, and that is not a failure. On resume, trace checks.
        with span("agent_approval_validation"):
            if (decision["approval_id"] != proposal["approval_id"] or
                    decision["digest"] != proposal["digest"] or
                    decision["actor"] != "approver" or
                    decision["choice"] not in ("approve", "reject") or
                    datetime.fromisoformat(decision["decided_at"]) >
                    datetime.fromisoformat(proposal["expires_at"])):
                raise ValueError("Invalid persisted decision")
            return {
                "decision": decision,
                "status": "approved" if decision["choice"] == "approve"
                else "rejected"
            }

    @traced_node("agent_node_finalize")
    def finalize(state):
        return {"report": {
            "outcome": state["status"],
            "analysis": state.get("analysis"),
            "proposal": state["proposal"],
            "decision": state["decision"],
            "remediation_executed": False
        }}

    @traced_node("agent_node_partial")
    def partial(state):
        return {"status": "partial_result", "report": {
            "outcome": "partial_result",
            "analysis": state.get("analysis"),
            "reason": "Budget exhausted or evidence unavailable",
            "remediation_executed": False
        }}

    b = StateGraph(RunState)
    for name, fn in (
        ("gather", gather), ("retrieve", retrieve), ("analyze", analyze),
        ("propose", propose), ("approval", approval),
        ("finalize", finalize), ("partial", partial)
    ):
        b.add_node(name, fn)
    b.add_edge(START, "gather")
    b.add_edge("gather", "retrieve")
    b.add_node("supervisor", supervisor)
    b.add_node("specialist", specialist)
    b.add_conditional_edges("retrieve", lambda s: "supervisor"
                            if s.get("mode") == "multi" and not s["tool_error"] else "analyze",
                            ["supervisor", "analyze"])
    b.add_conditional_edges("supervisor", delegate, ["specialist", "analyze"])
    b.add_edge("specialist", "analyze")
    b.add_conditional_edges("analyze", route, {
        "retrieve": "retrieve", "propose": "propose", "partial": "partial"
    })
    b.add_edge("propose", "approval")
    b.add_edge("approval", "finalize")
    b.add_edge("finalize", END)
    b.add_edge("partial", END)
    return b.compile(checkpointer=checkpointer)
