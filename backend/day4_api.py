"""Day 4 Agent API with Day 5 observability."""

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

# DAY 5 - Observability
from day5_observability import span


# =============================================
# 1. REQUEST MODELS
# =============================================

class RunStart(BaseModel):
    mode: Literal["single", "multi"] = "single"

    request_id: UUID

    question: str = Field(
        min_length=1,
        max_length=500
    )

    @field_validator("question")
    @classmethod
    def nonblank(cls, value):

        if not value.strip():

            raise ValueError("Blank question")

        return value.strip()


class Decision(BaseModel):

    decision_id: UUID

    approval_id: UUID

    digest: str = Field(
        pattern=r"^[0-9a-f]{64}$"
    )

    choice: Literal["approve", "reject"]


# =============================================
# 2. AUTHENTICATION
# =============================================

def get_actor(authorization: str = Header(default="")):

    # DAY 5: Measure authentication.
    # Never record authorization token values.

    with span("day4_authentication"):

        tokens = {

            "investigator": os.getenv(
                "ROOTSCOPE_DAY4_VIEW_TOKEN", ""
            ),

            "approver": os.getenv(
                "ROOTSCOPE_DAY4_APPROVER_TOKEN", ""
            )
        }

        if (
            any(not v for v in tokens.values())
            or len(set(tokens.values())) != 2
        ):

            raise HTTPException(
                503,
                "Day 4 authentication not configured"
            )

        if not authorization.startswith("Bearer "):

            raise HTTPException(
                401,
                "Bearer token required"
            )

        supplied = authorization[7:]

        for actor, token in tokens.items():

            if secrets.compare_digest(
                supplied.encode(),
                token.encode()
            ):

                return actor

        raise HTTPException(
            401,
            "Unauthorized"
        )


# =============================================
# 3. CREATE DAY 4 ROUTER
# =============================================

def create_day4_router(
    get_logs,
    data_dir=None,
    tool_reader=None
):

    router = APIRouter(
        tags=["Day 4 - Agent runs"]
    )

    base = Path(
        data_dir
        or Path(__file__).parent / "day4_data"
    )

    base.mkdir(
        parents=True,
        exist_ok=True
    )

    root = base / "scopes"

    db = str(base / "checkpoints.sqlite")

    # Single-process serialized runs.
    lock = Lock()


    # =========================================
    # 4. CONFIGURATION HELPER
    # =========================================

    def cfg(run_id):

        return {

            "configurable": {
                "thread_id": run_id
            },

            "recursion_limit": 24
        }


    # =========================================
    # 5. BUILD LANGGRAPH WORKFLOW
    # =========================================

    def build(
        saver,
        retriever_factory,
        llm_factory
    ):

        with span("agent_graph_build"):

            kwargs = (
                {"tool_reader": tool_reader}
                if tool_reader
                else {}
            )

            return make_graph(
                saver,
                root,
                retriever_factory,
                llm_factory,
                **kwargs
            )


    # =========================================
    # 6. RESPONSE VIEW
    # =========================================

    def view(snapshot):

        with span("agent_response_construction"):

            data = dict(snapshot.values)

            if not data:

                raise HTTPException(
                    404,
                    "Run not found"
                )

            # Hide internal retrieval scores.
            data.pop("hits", None)

            return {

                **data,

                "pending_interrupt": bool(
                    snapshot.interrupts
                )
            }


    # =========================================
    # 7. START AGENT RUN
    # =========================================

    @router.post("/incidents/{incident_id}/agent-runs")

    def start(

        incident_id: str,

        request: RunStart,

        actor=Depends(get_actor),

        rf=Depends(get_retriever_factory),

        lf=Depends(get_llm_factory)

    ):

        # DAY 5: Parent span covering agent start.

        with span("agent_run_start"):

            run_id = str(
                uuid5(
                    NAMESPACE_URL,
                    f"rootscope:{actor}:{request.request_id}"
                )
            )

            question = redact(request.question)

            config = cfg(run_id)

            with lock, SqliteSaver.from_conn_string(db) as saver:

                # STEP 1: Build graph.
                graph = build(saver, rf, lf)

                # STEP 2: Read saved checkpoint.
                with span("checkpoint_read"):

                    snap = graph.get_state(config)

                # STEP 3: Handle existing requests.
                if snap.values:

                    with span("agent_idempotency_check"):

                        if (
                            snap.values["incident_id"] != incident_id
                            or snap.values["question"] != question
                        ):

                            raise HTTPException(
                                409,
                                "Request ID already used"
                            )

                    # Recover interrupted process execution,
                    # but do not automatically approve actions.
                    if snap.next and not snap.interrupts:

                        with span("agent_crash_recovery"):

                            graph.invoke(
                                None,
                                config=config
                            )

                    return view(
                        graph.get_state(config)
                    )

                # STEP 4: Fetch incident logs.
                with span("agent_fetch_logs"):

                    logs = get_logs(incident_id)

                # STEP 5: Save isolated evidence scope.
                with span("agent_scope_persistence"):

                    try:

                        save_scope(
                            root,
                            run_id,
                            incident_id,
                            logs
                        )

                    except ValueError:

                        raise HTTPException(
                            413,
                            "Evidence scope too large"
                        ) from None

                # STEP 6: Execute LangGraph.
                with span("langgraph_initial_execution"):

                    graph.invoke({

                        "run_id": run_id,

                        "incident_id": incident_id,

                        "question": question,

                        "requested_by": actor,

                        "attempts": 0,

                        "status": "running",

                        "hits": [],

                        "ledger": []

                    }, config=config)

                # STEP 7: Return current workflow state.
                with span("checkpoint_final_read"):

                    snapshot = graph.get_state(config)

                return view(snapshot)


    # =========================================
    # 8. INSPECT AGENT RUN
    # =========================================

    @router.get("/agent-runs/{run_id}")

    def inspect(

        run_id: UUID,

        actor=Depends(get_actor),

        rf=Depends(get_retriever_factory),

        lf=Depends(get_llm_factory)

    ):

        with span("agent_run_inspection"):

            with lock, SqliteSaver.from_conn_string(db) as saver:

                graph = build(saver, rf, lf)

                with span("checkpoint_read"):

                    snapshot = graph.get_state(
                        cfg(str(run_id))
                    )

                return view(snapshot)


    # =========================================
    # 9. HUMAN APPROVAL OR REJECTION
    # =========================================

    @router.post("/agent-runs/{run_id}/decision")

    def review(

        run_id: UUID,

        decision: Decision,

        actor=Depends(get_actor),

        rf=Depends(get_retriever_factory),

        lf=Depends(get_llm_factory)

    ):

        # DAY 5: Parent span for approval workflow.

        with span("human_approval_review"):

            # STEP 1: Validate approver role.
            with span("approver_authorization"):

                if actor != "approver":

                    raise HTTPException(
                        403,
                        "Approver role required"
                    )

            config = cfg(str(run_id))

            with lock, SqliteSaver.from_conn_string(db) as saver:

                graph = build(saver, rf, lf)

                # STEP 2: Fetch workflow checkpoint.
                with span("checkpoint_read"):

                    snap = graph.get_state(config)

                current = view(snap)

                request = decision.model_dump(
                    mode="json"
                )

                # STEP 3: Handle duplicate decisions.
                with span("decision_idempotency_check"):

                    old = current.get("decision")

                    if old:

                        if all(
                            old.get(k) == v
                            for k, v in request.items()
                        ):

                            if snap.next and not snap.interrupts:

                                with span("decision_crash_recovery"):

                                    graph.invoke(
                                        None,
                                        config=config
                                    )

                            return view(
                                graph.get_state(config)
                            )

                        raise HTTPException(
                            409,
                            "Decision already recorded"
                        )

                # STEP 4: Validate pending approval.
                with span("approval_validation"):

                    proposal = current.get("proposal")

                    if not snap.interrupts or not proposal:

                        raise HTTPException(
                            409,
                            "Run is not awaiting approval"
                        )

                    if (
                        request["approval_id"]
                        != proposal["approval_id"]

                        or request["digest"]
                        != proposal["digest"]
                    ):

                        raise HTTPException(
                            409,
                            "Stale or altered proposal"
                        )

                # STEP 5: Validate expiration.
                with span("approval_expiration_check"):

                    decided_at = now()

                    if decided_at > datetime.fromisoformat(
                        proposal["expires_at"]
                    ):

                        raise HTTPException(
                            409,
                            "Approval expired; start a new run"
                        )

                # STEP 6: Server-generated identity and timestamp.
                value = {

                    **request,

                    "actor": actor,

                    "decided_at": decided_at.isoformat()
                }

                # STEP 7: Resume LangGraph after human decision.
                with span("langgraph_approval_resume"):

                    graph.invoke(
                        Command(resume=value),
                        config=config
                    )

                # STEP 8: Read final workflow state.
                with span("checkpoint_final_read"):

                    snapshot = graph.get_state(config)

                return view(snapshot)

    return router