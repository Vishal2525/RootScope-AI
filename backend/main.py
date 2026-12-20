from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, field_validator


# =============================================
# LOAD ENVIRONMENT VARIABLES
# =============================================

load_dotenv(Path(__file__).resolve().parent / ".env")


# =============================================
# IMPORTS: DAY 1 TO DAY 5
# =============================================

# Day 1 - Log ingestion and trace grouping
from log_parser import parse_log
from trace_utils import group_by_trace

# Day 2 - Hybrid search and reranking
from search_api import create_search_router

# Day 3 - Evidence-grounded LLM investigation
from investigation_api import create_investigation_router

# Day 4 - LangGraph, MCP and Human-in-the-Loop
from day4_api import create_day4_router

# Day 5 - Observability and Evaluation
from day5_api import install_day5


# =============================================
# INITIALIZE FASTAPI
# =============================================

app = FastAPI(title="RootScope AI")


# =============================================
# 1. INCIDENT MODELS
# =============================================

class IncidentCreate(BaseModel):

    title: str = Field(min_length=3)
    service: str = Field(min_length=1)

    severity: Literal[
        "low", "medium", "high", "critical"
    ]


class Incident(IncidentCreate):

    id: str
    created_at: datetime


# =============================================
# 2. LOG MODELS
# =============================================

class LogCreate(BaseModel):

    timestamp: datetime
    service: str = Field(min_length=1)
    level: Literal["INFO", "WARN", "ERROR"]
    message: str = Field(min_length=1)
    trace_id: str | None = None

    # Ensure timestamps contain timezone information.
    @field_validator("timestamp")
    @classmethod
    def validate_timestamp(cls, value: datetime):

        if value.utcoffset() is None:
            raise ValueError(
                "Timestamp must include timezone"
            )

        return value


class LogEntry(LogCreate):

    id: str
    incident_id: str


class RawLogCreate(BaseModel):

    raw_log: str
    trace_id: str | None = None


# =============================================
# 3. TEMPORARY IN-MEMORY STORAGE
# =============================================

# Incident ID -> Incident object
incidents: dict[str, Incident] = {}

# Incident ID -> List of logs
logs: dict[str, list[LogEntry]] = {}


# =============================================
# 4. REUSABLE HELPER FUNCTIONS
# =============================================

def require_incident(incident_id: str) -> Incident:

    if incident_id not in incidents:

        raise HTTPException(
            status_code=404,
            detail="Incident not found"
        )

    return incidents[incident_id]


def store_log(
    incident_id: str,
    payload: LogCreate
) -> LogEntry:

    # Verify that the incident exists.
    require_incident(incident_id)

    # Create a complete log entry.
    log = LogEntry(
        id=str(uuid4()),
        incident_id=incident_id,
        **payload.model_dump()
    )

    # Store the log under its incident.
    logs[incident_id].append(log)

    return log


# =============================================
# 5. HEALTH CHECK
# =============================================

@app.get("/health")
def health():

    return {"status": "ok"}


# =============================================
# 6. CREATE INCIDENT
# =============================================

@app.post(
    "/incidents",
    response_model=Incident,
    status_code=201
)
def create_incident(payload: IncidentCreate):

    # Generate a unique incident ID.
    incident_id = str(uuid4())

    # Create the incident object.
    incident = Incident(
        id=incident_id,
        created_at=datetime.now(timezone.utc),
        **payload.model_dump()
    )

    # Store the incident.
    incidents[incident_id] = incident

    # Initialize an empty log list.
    logs[incident_id] = []

    return incident


# =============================================
# 7. GET INCIDENT
# =============================================

@app.get(
    "/incidents/{incident_id}",
    response_model=Incident
)
def get_incident(incident_id: str):

    return require_incident(incident_id)


# =============================================
# 8. ADD STRUCTURED LOG
# =============================================

@app.post(
    "/incidents/{incident_id}/logs",
    response_model=LogEntry,
    status_code=201
)
def add_log(
    incident_id: str,
    payload: LogCreate
):

    return store_log(incident_id, payload)


# =============================================
# 9. GET ALL LOGS CHRONOLOGICALLY
# =============================================

@app.get(
    "/incidents/{incident_id}/logs",
    response_model=list[LogEntry]
)
def get_logs(incident_id: str):

    # Verify the incident.
    require_incident(incident_id)

    # Return logs sorted by timestamp.
    return sorted(
        logs[incident_id],
        key=lambda log: log.timestamp
    )


# =============================================
# 10. ADD RAW LOG
# =============================================

@app.post(
    "/incidents/{incident_id}/logs/raw",
    response_model=LogEntry,
    status_code=201
)
def add_raw_log(
    incident_id: str,
    payload: RawLogCreate
):

    # Step 1: Verify incident.
    require_incident(incident_id)

    try:

        # Step 2: Parse raw log.
        parsed = parse_log(payload.raw_log)

        # Step 3: Validate the parsed log.
        structured_log = LogCreate(
            **parsed,
            trace_id=payload.trace_id
        )

    except ValueError as exc:

        # Step 4: Handle invalid raw logs.
        raise HTTPException(
            status_code=422,
            detail=str(exc)
        ) from exc

    # Step 5: Store validated log.
    return store_log(
        incident_id,
        structured_log
    )


# =============================================
# 11. GROUP LOGS BY TRACE ID
# =============================================

@app.get(
    "/incidents/{incident_id}/traces",
    response_model=dict[str, list[LogEntry]]
)
def get_traces(incident_id: str):

    # Verify incident.
    require_incident(incident_id)

    # Fetch incident logs.
    incident_logs = logs[incident_id]

    # Group logs by trace ID.
    return group_by_trace(incident_logs)


# =============================================
# 12. DAY 2 - HYBRID EVIDENCE RETRIEVAL
# =============================================

# Responsibilities:
# 1. Evidence preparation
# 2. BM25 keyword search
# 3. Dense vector search using Qdrant
# 4. Reciprocal Rank Fusion (RRF)
# 5. Cross-Encoder reranking
# 6. Return top-K evidence

search_router = create_search_router(get_logs)

app.include_router(search_router)


# =============================================
# 13. DAY 3 - EVIDENCE-GROUNDED INVESTIGATION
# =============================================

# Responsibilities:
# 1. Retrieve incident logs
# 2. Reuse Day 2 retrieval engine
# 3. Prepare grounded prompts
# 4. Generate root-cause hypotheses
# 5. Validate structured output and citations
# 6. Store investigation results

investigation_router = create_investigation_router(
    get_logs
)

app.include_router(investigation_router)


# =============================================
# 14. DAY 4 - AGENTIC AI, MCP AND HITL
# =============================================

# Responsibilities:
# 1. LangGraph investigation workflow
# 2. Agent state management
# 3. Conditional routing
# 4. MCP tool execution
# 5. Human approval and rejection

day4_router = create_day4_router(get_logs)

app.include_router(day4_router)


# =============================================
# 15. DAY 5 - OBSERVABILITY AND EVALUATION
# =============================================

# Register Day 5 development endpoints:
#
# POST /day5/evaluate
# GET  /day5/metrics
#
# External evaluators are executed separately
# through day5_demo.py.

install_day5(app)