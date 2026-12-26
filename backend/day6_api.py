"""Day 6: authenticated HTTP routes backed by PostgreSQL.

Authorization comes before loading a cache entry, log, document or model.
The authenticated user's organization is never accepted from request JSON.
"""
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from database import get_db
from auth_api import CurrentUser
from permissions import Permission, require_permission
from repositories import IncidentRepository, LogRepository, InvestigationRepository
from tenant_scope import resolve_incident_scope
from cache import get_cache, incident_cache_key
from rate_limit import get_rate_limiter
from evidence import build_evidence
from log_parser import parse_log
from trace_utils import group_by_trace
from search_api import SearchRequest, SearchResponse, EvidenceHit, get_retriever_factory
from investigation_api import get_llm_factory
from investigation_models import InvestigationResponse, EvidenceSource
from investigator import investigate
from llm_client import ProviderConfigurationError, ProviderTimeout, ProviderFailure, InvalidModelOutput
from day5_observability import span, tenant_observation, metrics
from day5_evaluation import EvalRequest, evaluate_case

router = APIRouter()
read = require_permission(Permission.READ_INCIDENT)
write = require_permission(Permission.CREATE_INCIDENT)
ingest = require_permission(Permission.INGEST_LOGS)
analyze = require_permission(Permission.START_INVESTIGATION)
evaluate = require_permission(Permission.EVALUATE)


class IncidentCreate(BaseModel):
    title: str = Field(min_length=3, max_length=255)
    service: str = Field(min_length=1, max_length=100)
    severity: Literal["low", "medium", "high", "critical"]
    description: str = Field(default="", max_length=10000)


class Incident(IncidentCreate):
    id: str
    created_at: datetime
    status: str


class IncidentUpdate(BaseModel):
    description: str = Field(max_length=10000)


class LogCreate(BaseModel):
    timestamp: datetime
    service: str = Field(min_length=1, max_length=100)
    level: Literal["INFO", "WARN", "ERROR"]
    message: str = Field(min_length=1, max_length=32000)
    trace_id: str | None = Field(default=None, max_length=255)

    @field_validator("timestamp")
    @classmethod
    def validate_timestamp(cls, value):
        if value.utcoffset() is None:
            raise ValueError("Timestamp must include timezone")
        return value


class LogEntry(LogCreate):
    id: str
    incident_id: str


class RawLogCreate(BaseModel):
    raw_log: str = Field(max_length=33000)
    trace_id: str | None = Field(default=None, max_length=255)


def aware(value):
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def incident_view(row):
    return Incident(id=str(row.id), created_at=aware(row.created_at), title=row.title,
                    service=row.service, severity=row.severity, status=row.status,
                    description=row.description)


def log_view(row):
    return LogEntry(id=str(row.id), incident_id=str(row.incident_id),
                    timestamp=aware(row.timestamp), service=row.service, level=row.level,
                    message=row.message, trace_id=row.trace_id)


def scoped(db, user, incident_id):
    try:
        key = UUID(str(incident_id))
    except ValueError:
        raise HTTPException(404, "Incident not found") from None
    return resolve_incident_scope(db, user, key)


def scoped_logs(db, scope):
    return LogRepository(db, scope.organization_id, scope.incident_id).list_all()


def evidence_logs(db, scope):
    from uploads import file_logs, mask
    # Include trusted organization metadata for evidence and MCP validation.
    return [{**log_view(row).model_dump(mode="json"),
             "message": mask(row.message), "service": mask(row.service),
             "trace_id": mask(row.trace_id) if row.trace_id else None,
             "organization_id": str(row.organization_id)} for row in scoped_logs(db, scope)] + file_logs(db, scope)


def documents_for(db, scope):
    logs = evidence_logs(db, scope)
    docs = build_evidence(logs)
    if not all(d.source == "runbook" or (
        d.metadata.get("organization_id") == str(scope.organization_id) and
        d.metadata.get("incident_id") == str(scope.incident_id)) for d in docs):
        raise HTTPException(500, "Evidence scope mismatch")
    return logs, docs


def rate(limiter, user, operation, limit=10):
    limiter(f"{user.organization_id}:{user.id}:{operation}", limit, 60)


@router.post("/incidents", response_model=Incident, status_code=201)
def create_incident(payload: IncidentCreate, user: CurrentUser = Depends(write),
                    db: Session = Depends(get_db)):
    row = IncidentRepository(db, user.organization_id).create(**payload.model_dump())
    db.commit()
    return incident_view(row)


@router.get("/incidents", response_model=list[Incident])
def list_incidents(user=Depends(read), db=Depends(get_db)):
    return [incident_view(r) for r in IncidentRepository(db, user.organization_id).list_all()]


@router.get("/incidents/{incident_id}", response_model=Incident)
def get_incident(incident_id: str, user=Depends(read), db=Depends(get_db),
                 cache=Depends(get_cache)):
    scope = scoped(db, user, incident_id)  # Never trust cache as proof of access.
    repo = IncidentRepository(db, scope.organization_id)
    key = incident_cache_key(scope.organization_id, scope.incident_id)
    return cache.get_or_load(key, lambda: incident_view(repo.get(scope.incident_id)).model_dump(mode="json"), ttl=30)


@router.patch("/incidents/{incident_id}", response_model=Incident)
def update_incident(incident_id: str, payload: IncidentUpdate, user=Depends(write),
                    db=Depends(get_db), cache=Depends(get_cache)):
    scope = scoped(db, user, incident_id)
    row = IncidentRepository(db, scope.organization_id).update_description(scope.incident_id, payload.description)
    db.commit()  # Database is the source of truth.
    cache.invalidate(incident_cache_key(scope.organization_id, scope.incident_id))
    return incident_view(row)


def persist_log(db, scope, payload):
    row = LogRepository(db, scope.organization_id, scope.incident_id).add(**payload.model_dump())
    db.commit()
    return log_view(row)


@router.post("/incidents/{incident_id}/logs", response_model=LogEntry, status_code=201)
def add_log(incident_id: str, payload: LogCreate, user=Depends(ingest), db=Depends(get_db)):
    return persist_log(db, scoped(db, user, incident_id), payload)


@router.post("/incidents/{incident_id}/logs/raw", response_model=LogEntry, status_code=201)
def add_raw_log(incident_id: str, payload: RawLogCreate, user=Depends(ingest), db=Depends(get_db)):
    scope = scoped(db, user, incident_id)
    try:
        log = LogCreate(**parse_log(payload.raw_log), trace_id=payload.trace_id)
    except ValueError:
        raise HTTPException(422, "Invalid raw log") from None
    return persist_log(db, scope, log)


@router.get("/incidents/{incident_id}/logs", response_model=list[LogEntry])
def get_logs(incident_id: str, user=Depends(read), db=Depends(get_db)):
    return [log_view(r) for r in scoped_logs(db, scoped(db, user, incident_id))]


@router.get("/incidents/{incident_id}/traces", response_model=dict[str, list[LogEntry]])
def get_traces(incident_id: str, user=Depends(read), db=Depends(get_db)):
    return group_by_trace([log_view(r) for r in scoped_logs(db, scoped(db, user, incident_id))])


@router.post("/incidents/{incident_id}/search", response_model=SearchResponse)
def search_incident(incident_id: str, request: SearchRequest, user=Depends(read),
                    db=Depends(get_db), rf=Depends(get_retriever_factory), limiter=Depends(get_rate_limiter)):
    scope = scoped(db, user, incident_id)
    rate(limiter, user, "search", 30)
    with tenant_observation(scope.organization_id), span("search_request"):
        with span("build_scoped_evidence"):
            _, documents = documents_for(db, scope)
            db.rollback()  # Release transaction before expensive AI work.
        with span("hybrid_retrieval"):
            hits = rf().search(request.query, documents, top_k=request.top_k,
                               candidate_k=request.candidate_k, rerank=request.rerank)
        return SearchResponse(incident_id=str(scope.incident_id), query=request.query,
                              total_evidence=len(documents), results=[
            EvidenceHit(id=h.document.id, text=h.document.text, source=h.document.source,
                        metadata=h.document.metadata, bm25_score=h.bm25_score,
                        vector_score=h.vector_score, rrf_score=h.rrf_score,
                        rerank_score=h.rerank_score) for h in hits])


@router.post("/incidents/{incident_id}/investigate", response_model=InvestigationResponse)
def investigate_incident(incident_id: str, request: SearchRequest, user=Depends(analyze),
                         db=Depends(get_db), rf=Depends(get_retriever_factory),
                         lf=Depends(get_llm_factory), limiter=Depends(get_rate_limiter)):
    scope = scoped(db, user, incident_id)
    rate(limiter, user, "investigate", 5)
    from quotas import reserve
    with reserve(db, user.principal), tenant_observation(scope.organization_id), span("investigation_request"):
        logs, documents = documents_for(db, scope)
        db.rollback()
        try:
            hits = rf().search(request.query, documents, top_k=request.top_k,
                               candidate_k=request.candidate_k, rerank=request.rerank) if logs else []
            result = investigate(str(scope.incident_id), request.query, hits, lf)
        except ProviderConfigurationError:
            raise HTTPException(503, "LLM provider is not configured") from None
        except ProviderTimeout:
            raise HTTPException(504, "LLM request timed out") from None
        except ProviderFailure:
            raise HTTPException(503, "LLM provider unavailable") from None
        except InvalidModelOutput:
            raise HTTPException(502, "Invalid investigation output") from None
        InvestigationRepository(db, scope.organization_id, scope.incident_id).save(result.model_dump(mode="json"))
        db.commit()
        return result


def latest(db, user, incident_id):
    scope = scoped(db, user, incident_id)
    row = InvestigationRepository(db, scope.organization_id, scope.incident_id).latest()
    if row is None:
        raise HTTPException(404, "No investigation yet")
    return InvestigationResponse.model_validate(row.result)


@router.get("/incidents/{incident_id}/analysis", response_model=InvestigationResponse)
def latest_analysis(incident_id: str, user=Depends(read), db=Depends(get_db)):
    return latest(db, user, incident_id)


@router.get("/incidents/{incident_id}/evidence", response_model=list[EvidenceSource])
def latest_evidence(incident_id: str, user=Depends(read), db=Depends(get_db)):
    return latest(db, user, incident_id).evidence


@router.post("/day5/evaluate")
def evaluate_endpoint(request: EvalRequest, user=Depends(evaluate), limiter=Depends(get_rate_limiter)):
    rate(limiter, user, "evaluate", 10)
    with tenant_observation(user.organization_id), span("offline_evaluation"):
        try:
            return evaluate_case(request)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc


@router.get("/day5/metrics")
def get_metrics(user=Depends(evaluate)):
    return metrics(user.organization_id)
