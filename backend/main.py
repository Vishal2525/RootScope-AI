
from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field


app = FastAPI(title="RootScope AI")


# 1. Define the data models

class IncidentCreate(BaseModel):
    title: str = Field(min_length=3)
    service: str = Field(min_length=1)
    severity: Literal["low", "medium", "high", "critical"]


class Incident(IncidentCreate):
    id: str
    created_at: datetime


class LogCreate(BaseModel):
    timestamp: datetime
    service: str
    level: Literal["INFO", "WARN", "ERROR"]
    message: str = Field(min_length=1)
    trace_id: str | None = None


class LogEntry(LogCreate):
    id: str
    incident_id: str


# 2. Temporary storage

incidents: dict[str, Incident] = {}
logs: dict[str, list[LogEntry]] = {}


# 3. Health endpoint

@app.get("/health")
def health():
    return {"status": "ok"}


# 4. Create incident

@app.post("/incidents", response_model=Incident, status_code=201)
def create_incident(payload: IncidentCreate):

    incident_id = str(uuid4())

    incident = Incident(
        id=incident_id,
        created_at=datetime.now(timezone.utc),
        **payload.model_dump()
    )

    incidents[incident_id] = incident
    logs[incident_id] = []

    return incident


# 5. Retrieve incident

@app.get("/incidents/{incident_id}", response_model=Incident)
def get_incident(incident_id: str):

    if incident_id not in incidents:
        raise HTTPException(status_code=404, detail="Incident not found")

    return incidents[incident_id]


# 6. Add log entry

@app.post(
    "/incidents/{incident_id}/logs",
    response_model=LogEntry,
    status_code=201
)
def add_log(incident_id: str, payload: LogCreate):

    if incident_id not in incidents:
        raise HTTPException(status_code=404, detail="Incident not found")

    log = LogEntry(
        id=str(uuid4()),
        incident_id=incident_id,
        **payload.model_dump()
    )

    logs[incident_id].append(log)

    return log


# 7. Retrieve logs chronologically

@app.get(
    "/incidents/{incident_id}/logs",
    response_model=list[LogEntry]
)
def get_logs(incident_id: str):

    if incident_id not in incidents:
        raise HTTPException(status_code=404, detail="Incident not found")

    return sorted(
        logs[incident_id],
        key=lambda item: item.timestamp
    )
    