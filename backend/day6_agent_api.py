"""Day 6 secure agent API. PostgreSQL owns identities and authorization;
LangGraph SQLite checkpoints preserve resumable graph state on local disk.
Only one application worker may use this local checkpoint implementation.
"""
from datetime import datetime
from pathlib import Path
from threading import Lock
from uuid import UUID, uuid5, NAMESPACE_URL

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from database import get_db
from db_models import AgentRun, Approval, Investigation
from permissions import Permission, require_permission
from day4_api import RunStart, Decision
from day4_workflow import make_graph, save_scope, now, digest
from search_api import get_retriever_factory
from investigation_api import get_llm_factory
from investigator import redact
from tenant_scope import TenantScope
from day6_api import scoped, evidence_logs, rate
from rate_limit import get_rate_limiter
from day5_observability import span, tenant_observation

read = require_permission(Permission.READ_INCIDENT)
start_permission = require_permission(Permission.START_INVESTIGATION)
approve = require_permission(Permission.APPROVE_REMEDIATION)


def create_agent_router(data_dir=None, tool_reader=None):
    router = APIRouter(tags=["Agent runs"])
    base = Path(data_dir or Path(__file__).parent / "day6_data")
    root = base / "scopes"
    checkpoint_db = str(base / "checkpoints.sqlite")
    lock = Lock()

    def build(saver, rf, lf):
        return make_graph(saver, root, rf, lf, **({"tool_reader": tool_reader} if tool_reader else {}))

    def config(run):
        scope = TenantScope(run.organization_id, run.incident_id)
        return {"configurable": {"thread_id": scope.thread_id(run.id)}, "recursion_limit": 24}

    def owned_run(db, user, run_id):
        run = db.scalar(select(AgentRun).where(
            AgentRun.id == run_id, AgentRun.organization_id == user.organization_id))
        if run is None:
            raise HTTPException(404, "Run not found")
        # Confirm that the incident remains inside the authenticated tenant.
        scoped(db, user, run.incident_id)
        return run

    def view(snapshot, run):
        state = dict(snapshot.values)
        if not state:
            raise HTTPException(404, "Run has no checkpoint; retry start")
        # Defense in depth: checkpoint must match the durable ownership row.
        if (state.get("organization_id") != str(run.organization_id) or
                state.get("incident_id") != str(run.incident_id) or
                state.get("run_id") != str(run.id) or
                state.get("requested_by") != str(run.requested_by)):
            raise HTTPException(409, "Checkpoint ownership mismatch")
        state.pop("hits", None)
        return {**state, "pending_interrupt": bool(snapshot.interrupts)}

    def persist_approval(db, run, state):
        # Checkpoint and PostgreSQL are separate stores. Idempotent audit write
        # allows the same decision to repair an interrupted database commit.
        decision = state.get("decision")
        if not decision or state["status"] not in ("approved", "rejected"):
            return
        old = db.scalar(select(Approval).where(
            Approval.run_id == run.id, Approval.organization_id == run.organization_id,
            Approval.incident_id == run.incident_id))
        if old:
            if (old.decision_id != UUID(decision["decision_id"]) or
                    old.actor_id != UUID(decision["actor_id"]) or
                    old.decision != state["status"] or old.proposal_digest != decision["digest"]):
                raise HTTPException(409, "Approval audit mismatch")
            return
        db.add(Approval(
            organization_id=run.organization_id, incident_id=run.incident_id,
            actor_id=UUID(decision["actor_id"]), decision=state["status"],
            run_id=run.id, decision_id=UUID(decision["decision_id"]),
            proposal_digest=decision["digest"],
            reason="Reviewed read-only plan; no remediation executed"))
        db.commit()

    @router.post("/incidents/{incident_id}/agent-runs")
    def start(incident_id: str, request: RunStart, user=Depends(start_permission),
              db=Depends(get_db), rf=Depends(get_retriever_factory),
              lf=Depends(get_llm_factory), limiter=Depends(get_rate_limiter)):
        scope = scoped(db, user, incident_id)
        rate(limiter, user, "agent-start", 5)
        run_id = uuid5(NAMESPACE_URL, f"rootscope:v6:{user.organization_id}:{user.id}:{request.request_id}")
        question = redact(request.question)
        base.mkdir(parents=True, exist_ok=True)
        with lock, tenant_observation(user.organization_id), span("agent_run_start"):
            run = db.scalar(select(AgentRun).where(
                AgentRun.id == run_id, AgentRun.organization_id == user.organization_id))
            if run is not None:
                if run.incident_id != scope.incident_id or run.question != question:
                    raise HTTPException(409, "Request ID already used")
            else:
                run = AgentRun(id=run_id, organization_id=scope.organization_id,
                               incident_id=scope.incident_id, requested_by=user.id,
                               request_id=request.request_id, question=question)
                db.add(run)
                db.commit()
            with SqliteSaver.from_conn_string(checkpoint_db) as saver:
                graph = build(saver, rf, lf)
                cfg = config(run)
                snap = graph.get_state(cfg)
                if snap.values:
                    view(snap, run)
                    if snap.values.get("mode", "single") != request.mode:
                        raise HTTPException(409, "Request ID already used for another mode")
                    if snap.next and not snap.interrupts:
                        graph.invoke(None, config=cfg)
                else:
                    try:
                        save_scope(root, str(run.id), str(run.incident_id),
                                   evidence_logs(db, scope), str(run.organization_id))
                    except ValueError:
                        raise HTTPException(413, "Evidence scope invalid or too large") from None
                    from quotas import reserve
                    with reserve(db, user.principal):
                        graph.invoke({"run_id": str(run.id), "organization_id": str(run.organization_id),
                                      "incident_id": str(run.incident_id), "question": question,
                                      "requested_by": str(user.id), "attempts": 0, "status": "running", "mode": request.mode,
                                      "hits": [], "ledger": []}, config=cfg)
                current = view(graph.get_state(cfg), run)
                persist_approval(db, run, current)
                return current

    @router.get("/workspace/activity")
    def activity(user=Depends(read), db=Depends(get_db),
                 rf=Depends(get_retriever_factory), lf=Depends(get_llm_factory)):
        """Recent organization activity. Never return checkpoint contents or prompts."""
        org = user.organization_id
        events = [dict(kind="report", id=key, incident_id=incident, created=created,
                       status="completed") for key, incident, created in db.execute(
            select(Investigation.id, Investigation.incident_id, Investigation.created_at)
            .where(Investigation.organization_id == org)
            .order_by(Investigation.created_at.desc()).limit(50))]
        runs = db.scalars(select(AgentRun).where(AgentRun.organization_id == org)
                          .order_by(AgentRun.created_at.desc()).limit(50)).all()
        if runs and Path(checkpoint_db).is_file():
            with SqliteSaver.from_conn_string(checkpoint_db) as saver:
                graph = build(saver, rf, lf)
                for run in runs:
                    snap = graph.get_state(config(run))
                    state = view(snap, run) if snap.values else {}
                    events.append(dict(kind="agent", id=run.id, incident_id=run.incident_id,
                        created=run.created_at, status=state.get("status", "unavailable"),
                        mode=state.get("mode", "single"),
                        timings=[dict(role=f["role"], ms=f["latency_ms"]) for f in state.get("findings", [])]))
        return sorted(events, key=lambda e: e["created"], reverse=True)[:50]

    @router.get("/workspace/reports/{key}")
    def saved_report(key: UUID, user=Depends(read), db=Depends(get_db)):
        report = db.scalar(select(Investigation).where(Investigation.id == key,
                           Investigation.organization_id == user.organization_id))
        if report is None:
            raise HTTPException(404, "Report unavailable")
        scoped(db, user, report.incident_id)
        return report.result

    @router.get("/agent-runs/{run_id}")
    def inspect(run_id: UUID, user=Depends(read), db=Depends(get_db),
                rf=Depends(get_retriever_factory), lf=Depends(get_llm_factory)):
        run = owned_run(db, user, run_id)
        with lock, tenant_observation(user.organization_id), span("agent_run_inspection"), SqliteSaver.from_conn_string(checkpoint_db) as saver:
            return view(build(saver, rf, lf).get_state(config(run)), run)

    @router.post("/agent-runs/{run_id}/decision")
    def review(run_id: UUID, decision: Decision, user=Depends(approve),
               db=Depends(get_db), rf=Depends(get_retriever_factory),
               lf=Depends(get_llm_factory), limiter=Depends(get_rate_limiter)):
        run = owned_run(db, user, run_id)
        rate(limiter, user, "agent-review", 10)
        with lock, tenant_observation(user.organization_id), span("human_approval_review"), SqliteSaver.from_conn_string(checkpoint_db) as saver:
            graph = build(saver, rf, lf)
            cfg = config(run)
            snap = graph.get_state(cfg)
            current = view(snap, run)
            request = decision.model_dump(mode="json")
            old = current.get("decision")
            if old:
                # Same decision by same identity is safe to retry.
                if old.get("actor_id") != str(user.id) or any(old.get(k) != v for k, v in request.items()):
                    raise HTTPException(409, "Decision already recorded")
                if snap.next and not snap.interrupts:
                    graph.invoke(None, config=cfg)
            else:
                proposal = current.get("proposal")
                if not snap.interrupts or not proposal:
                    raise HTTPException(409, "Run is not awaiting approval")
                if (request["approval_id"] != proposal["approval_id"] or
                        request["digest"] != proposal["digest"] or
                        digest(proposal["plan"]) != proposal["digest"]):
                    raise HTTPException(409, "Stale or altered proposal")
                decided_at = now()
                if decided_at > datetime.fromisoformat(proposal["expires_at"]):
                    raise HTTPException(409, "Approval expired; start a new run")
                graph.invoke(Command(resume={**request, "actor": "approver",
                                             "actor_id": str(user.id),
                                             "decided_at": decided_at.isoformat()}), config=cfg)
            current = view(graph.get_state(cfg), run)
            persist_approval(db, run, current)
            return current

    return router
