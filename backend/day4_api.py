"""Local single-team API; add router to existing main.py."""
import os
import secrets
from threading import Lock
from datetime import datetime
from pathlib import Path
from uuid import UUID, uuid5, NAMESPACE_URL
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field, field_validator
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from search_api import get_retriever_factory
from investigation_api import get_llm_factory
from investigator import redact
from day4_workflow import make_graph, save_scope, now


class RunStart(BaseModel):
    request_id: UUID
    question: str = Field(min_length=1, max_length=500)

    @field_validator("question")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("Blank question")
        return value.strip()


class Decision(BaseModel):
    decision_id: UUID
    approval_id: UUID
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    choice: Literal["approve", "reject"]


def get_actor(authorization: str = Header(default="")):
    # Local teaching authentication only. Keep these secrets in .env.
    tokens = {
        "investigator": os.getenv("ROOTSCOPE_DAY4_VIEW_TOKEN", ""),
        "approver": os.getenv("ROOTSCOPE_DAY4_APPROVER_TOKEN", "")
    }
    if (any(not v for v in tokens.values()) or
            len(set(tokens.values())) != 2):
        raise HTTPException(503, "Day 4 authentication not configured")
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "Bearer token required")
    supplied = authorization[7:]
    for actor, token in tokens.items():
        if secrets.compare_digest(supplied.encode(), token.encode()):
            return actor
    raise HTTPException(401, "Unauthorized")


def create_day4_router(get_logs, data_dir=None, tool_reader=None):
    router = APIRouter(tags=["Day 4 - Agent runs"])
    base = Path(data_dir or Path(__file__).parent / "day4_data")
    base.mkdir(parents=True, exist_ok=True)
    root = base / "scopes"
    db = str(base / "checkpoints.sqlite")
    lock = Lock()  # Single-process serialized runs, not distributed locking.

    def cfg(run_id):
        return {"configurable": {"thread_id": run_id},
                "recursion_limit": 24}

    def build(saver, retriever_factory, llm_factory):
        kwargs = {"tool_reader": tool_reader} if tool_reader else {}
        return make_graph(saver, root, retriever_factory, llm_factory,
                          **kwargs)

    def view(snapshot):
        data = dict(snapshot.values)
        if not data:
            raise HTTPException(404, "Run not found")
        # Hide internal hit scores from this public API.
        data.pop("hits", None)
        return {**data, "pending_interrupt": bool(snapshot.interrupts)}

    @router.post("/incidents/{incident_id}/agent-runs")
    def start(incident_id: str, request: RunStart,
              actor=Depends(get_actor),
              rf=Depends(get_retriever_factory),
              lf=Depends(get_llm_factory)):
        # All authenticated roles belong to ONE local team's incident set.
        # Day 6 will enforce per-tenant authorization against a real DB.
        run_id = str(uuid5(NAMESPACE_URL,
                           f"rootscope:{actor}:{request.request_id}"))
        question = redact(request.question)
        config = cfg(run_id)
        with lock, SqliteSaver.from_conn_string(db) as saver:
            graph = build(saver, rf, lf)
            snap = graph.get_state(config)
            if snap.values:
                if (snap.values["incident_id"] != incident_id or
                        snap.values["question"] != question):
                    raise HTTPException(409, "Request ID already used")
                # If a process crashed between nodes, resume pending work.
                # Do not resume approval or rerun a finished investigation.
                if snap.next and not snap.interrupts:
                    graph.invoke(None, config=config)
                return view(graph.get_state(config))

            logs = get_logs(incident_id)  # Existing Day 1 404 behavior.
            try:
                save_scope(root, run_id, incident_id, logs)
            except ValueError:
                raise HTTPException(413, "Evidence scope too large") from None
            graph.invoke({
                "run_id": run_id, "incident_id": incident_id,
                "question": question, "requested_by": actor,
                "attempts": 0, "status": "running",
                "hits": [], "ledger": []
            }, config=config)
            return view(graph.get_state(config))

    @router.get("/agent-runs/{run_id}")
    def inspect(run_id: UUID, actor=Depends(get_actor),
                rf=Depends(get_retriever_factory),
                lf=Depends(get_llm_factory)):
        with lock, SqliteSaver.from_conn_string(db) as saver:
            graph = build(saver, rf, lf)
            return view(graph.get_state(cfg(str(run_id))))

    @router.post("/agent-runs/{run_id}/decision")
    def review(run_id: UUID, decision: Decision,
               actor=Depends(get_actor),
               rf=Depends(get_retriever_factory),
               lf=Depends(get_llm_factory)):
        if actor != "approver":
            raise HTTPException(403, "Approver role required")
        config = cfg(str(run_id))
        with lock, SqliteSaver.from_conn_string(db) as saver:
            graph = build(saver, rf, lf)
            snap = graph.get_state(config)
            current = view(snap)
            request = decision.model_dump(mode="json")
            old = current.get("decision")
            if old:
                # Same retry returns the stored outcome; conflicting retry fails.
                if all(old.get(k) == v for k, v in request.items()):
                    if snap.next and not snap.interrupts:
                        graph.invoke(None, config=config)
                    return view(graph.get_state(config))
                raise HTTPException(409, "Decision already recorded")
            proposal = current.get("proposal")
            if not snap.interrupts or not proposal:
                raise HTTPException(409, "Run is not awaiting approval")
            if (request["approval_id"] != proposal["approval_id"] or
                    request["digest"] != proposal["digest"]):
                raise HTTPException(409, "Stale or altered proposal")
            decided_at = now()
            if decided_at > datetime.fromisoformat(proposal["expires_at"]):
                raise HTTPException(409, "Approval expired; start a new run")
            # Identity and timestamp are generated by the server.
            value = {**request, "actor": actor,
                     "decided_at": decided_at.isoformat()}
            graph.invoke(Command(resume=value), config=config)
            return view(graph.get_state(config))

    return router
