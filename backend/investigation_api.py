"""Day 3 FastAPI routes. Register once in main.py; no Day 1/2 rewrites."""
from threading import Lock
from fastapi import APIRouter, Depends, HTTPException
from evidence import build_evidence
from search_api import SearchRequest, get_retriever_factory
from llm_client import (get_llm_client, InvalidModelOutput, ProviderFailure,
                        ProviderTimeout, ProviderConfigurationError)
from investigator import investigate
from investigation_models import InvestigationResponse, EvidenceSource

def get_llm_factory():
    # Delay provider setup until the investigator has enough evidence.
    return get_llm_client

def create_investigation_router(get_logs):
    router = APIRouter(tags=["Day 3 — Evidence-grounded investigation"])
    # Prototype only. Keep latest successful result + its evidence together.
    latest = {}
    lock = Lock()

    @router.post("/incidents/{incident_id}/investigate", response_model=InvestigationResponse)
    def analyze(incident_id: str, request: SearchRequest,
                retriever_factory=Depends(get_retriever_factory),
                llm_factory=Depends(get_llm_factory)):
        logs = get_logs(incident_id)  # Existing Day 1 404 behavior.
        try:
            hits = []
            if logs:
                documents = build_evidence(logs)
                hits = retriever_factory().search(
                    request.query, documents, top_k=request.top_k,
                    candidate_k=request.candidate_k, rerank=request.rerank)
            response = investigate(incident_id, request.query, hits, llm_factory)
        except ProviderConfigurationError:
            raise HTTPException(503, "LLM provider is not configured") from None
        except ProviderTimeout:
            raise HTTPException(504, "LLM request timed out") from None
        except ProviderFailure:
            raise HTTPException(503, "LLM provider unavailable") from None
        except InvalidModelOutput:
            raise HTTPException(502, "Invalid investigation output") from None
        # Failed generations do not replace the last valid analysis.
        with lock:
            latest[incident_id] = response
        return response

    def get_latest(incident_id):
        get_logs(incident_id)
        with lock:
            result = latest.get(incident_id)
        if result is None:
            raise HTTPException(404, "No investigation yet")
        return result

    @router.get("/incidents/{incident_id}/analysis", response_model=InvestigationResponse)
    def latest_analysis(incident_id: str):
        return get_latest(incident_id)

    @router.get("/incidents/{incident_id}/evidence", response_model=list[EvidenceSource])
    def latest_evidence(incident_id: str):
        return get_latest(incident_id).evidence

    return router
