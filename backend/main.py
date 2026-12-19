from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, field_validator

# NEW: Day 3 - Load the existing backend/.env configuration.
# Existing shell environment variables take precedence.
load_dotenv(Path(__file__).resolve().parent / ".env")

# Day 1 imports
from log_parser import parse_log
from trace_utils import group_by_trace

# Day 2 import
from search_api import create_search_router

# NEW: Day 3 import
from investigation_api import create_investigation_router


app = FastAPI(title="RootScope AI")


# =============================================
# 1. INCIDENT MODELS
# =============================================

class IncidentCreate(BaseModel):
    title: str = Field(min_length=3)
    service: str = Field(min_length=1)
    severity: Literal["low", "medium", "high", "critical"]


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

    # Validate timezone information.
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

    # Verify incident before storing the log.
    require_incident(incident_id)

    # Generate a complete LogEntry object.
    log = LogEntry(
        id=str(uuid4()),
        incident_id=incident_id,
        **payload.model_dump()
    )

    # Store log under its incident.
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

    # Create complete incident object.
    incident = Incident(
        id=incident_id,
        created_at=datetime.now(timezone.utc),
        **payload.model_dump()
    )

    # Store incident.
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

    # Validate incident ID.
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

    # STEP 1: Verify incident.
    require_incident(incident_id)

    try:

        # STEP 2: Parse raw log.
        parsed = parse_log(payload.raw_log)

        # STEP 3: Convert parsed dictionary
        # into a validated Pydantic model.
        structured_log = LogCreate(
            **parsed,
            trace_id=payload.trace_id
        )

    except ValueError as exc:

        # STEP 4: Handle invalid raw logs.
        raise HTTPException(
            status_code=422,
            detail=str(exc)
        ) from exc

    # STEP 5: Store validated log.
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

    # Fetch associated logs.
    incident_logs = logs[incident_id]

    # Group logs by trace ID.
    return group_by_trace(incident_logs)


# =============================================
# 12. DAY 2 - HYBRID EVIDENCE RETRIEVAL
# =============================================

# Pass the existing get_logs function to
# our Day 2 search router.
#
# The router internally performs:
#
# 1. Evidence preparation
# 2. BM25 keyword search
# 3. Dense vector search using Qdrant
# 4. Reciprocal Rank Fusion (RRF)
# 5. Cross-Encoder reranking
# 6. Return top-K relevant evidence

search_router = create_search_router(get_logs)

# Register Day 2 endpoints with FastAPI.
app.include_router(search_router)


# =============================================
# 13. DAY 3 - EVIDENCE-GROUNDED LLM INVESTIGATION
# =============================================

# Pass the existing get_logs function to the Day 3 router.
#
# The router internally performs:
#
# 1. Retrieve existing incident logs
# 2. Reuse the Day 2 hybrid retrieval engine
# 3. Prepare evidence and grounded prompts
# 4. Generate root-cause hypotheses with the LLM
# 5. Validate structured output and evidence citations
# 6. Store the latest valid analysis and its evidence

investigation_router = create_investigation_router(get_logs)

# Register Day 3 investigation endpoints with FastAPI.
app.include_router(investigation_router)

from day4_api import create_day4_router

app.include_router(create_day4_router(get_logs))
