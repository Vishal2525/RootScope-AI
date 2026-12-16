
from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, field_validator

# Import our hands-on assignment functions.
from log_parser import parse_log
from trace_utils import group_by_trace


app = FastAPI(title="RootScope AI")


# =============================================
# 1. INCIDENT MODELS
# =============================================

# Data received from the client.
class IncidentCreate(BaseModel):
    title: str = Field(min_length=3)
    service: str = Field(min_length=1)
    severity: Literal["low", "medium", "high", "critical"]


# Complete incident with server-generated fields.
class Incident(IncidentCreate):
    id: str
    created_at: datetime


# =============================================
# 2. LOG MODELS
# =============================================

# Structured log received from the client.
class LogCreate(BaseModel):
    timestamp: datetime
    service: str = Field(min_length=1)
    level: Literal["INFO", "WARN", "ERROR"]
    message: str = Field(min_length=1)
    trace_id: str | None = None

    # Validate timezone information.
    # Prevents errors when sorting timestamps.
    @field_validator("timestamp")
    @classmethod
    def validate_timestamp(cls, value: datetime):

        if value.utcoffset() is None:
            raise ValueError(
                "Timestamp must include timezone"
            )

        return value


# Complete stored log.
class LogEntry(LogCreate):
    id: str
    incident_id: str


# Model for receiving raw text logs.
class RawLogCreate(BaseModel):
    raw_log: str
    trace_id: str | None = None


# =============================================
# 3. TEMPORARY IN-MEMORY STORAGE
# =============================================

# Maps incident ID to incident details.
incidents: dict[str, Incident] = {}

# Maps incident ID to its associated logs.
logs: dict[str, list[LogEntry]] = {}


# =============================================
# 4. REUSABLE HELPER FUNCTIONS
# =============================================

def require_incident(incident_id: str) -> Incident:

    # Check whether the incident exists.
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

    # Verify the incident before storing a log.
    require_incident(incident_id)

    # Generate a unique log ID.
    log = LogEntry(
        id=str(uuid4()),
        incident_id=incident_id,
        **payload.model_dump()
    )

    # Associate the log with its incident.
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

    # Create the complete incident object.
    incident = Incident(
        id=incident_id,
        created_at=datetime.now(timezone.utc),
        **payload.model_dump()
    )

    # Save incident in temporary storage.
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

    # Reuse common storage logic.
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
# 10. ADD RAW LOG — HANDS-ON ASSIGNMENT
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

    # STEP 1: Check if incident exists.
    require_incident(incident_id)

    try:

        # STEP 2: Convert raw text into a dictionary.
        parsed = parse_log(payload.raw_log)

        # STEP 3: Convert dictionary into
        # a validated Pydantic model.
        structured_log = LogCreate(
            **parsed,
            trace_id=payload.trace_id
        )

    except ValueError as exc:

        # STEP 4: Return HTTP 422 for malformed logs.
        raise HTTPException(
            status_code=422,
            detail=str(exc)
        ) from exc

    # STEP 5: Store the structured log.
    # Reuse the same logic as add_log().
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

    # STEP 1: Check if incident exists.
    require_incident(incident_id)

    # STEP 2: Fetch all logs of this incident.
    incident_logs = logs[incident_id]

    # STEP 3: Group logs using our utility function.
    # Every group is sorted chronologically.
    return group_by_trace(incident_logs)
