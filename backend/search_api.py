"""FastAPI adapter; keeps Day 1 storage and endpoints unchanged."""
from collections.abc import Callable
from typing import Any
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator, model_validator
from evidence import build_evidence
from retrieval import HybridRetriever, get_retriever


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    top_k: int = Field(default=5, ge=1, le=20)
    candidate_k: int = Field(default=20, ge=1, le=100)
    rerank: bool = True

    @field_validator("query")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("query cannot be blank")
        return value.strip()

    @model_validator(mode="after")
    def valid_limits(self):
        if self.top_k > self.candidate_k:
            raise ValueError("top_k must not exceed candidate_k")
        return self


class EvidenceHit(BaseModel):
    id: str
    text: str
    source: str
    metadata: dict[str, Any]
    bm25_score: float | None
    vector_score: float | None
    rrf_score: float
    rerank_score: float | None


class SearchResponse(BaseModel):
    incident_id: str
    query: str
    total_evidence: int
    results: list[EvidenceHit]


def get_retriever_factory() -> Callable[[], HybridRetriever]:
    return get_retriever


def create_search_router(get_logs: Callable) -> APIRouter:
    router = APIRouter(tags=["Day 2 — Evidence retrieval"])

    @router.post("/incidents/{incident_id}/search", response_model=SearchResponse)
    def search_incident(incident_id: str, request: SearchRequest,
                        # Inject a lazy factory so a missing incident returns 404
                        # before the first potentially expensive model load.
                        retriever_factory: Callable[[], HybridRetriever] = Depends(get_retriever_factory)):
        logs = get_logs(incident_id)  # Day 1 performs the 404 check here.
        documents = build_evidence(logs)
        hits = retriever_factory().search(request.query, documents,
                                          top_k=request.top_k, candidate_k=request.candidate_k,
                                          rerank=request.rerank)
        return SearchResponse(incident_id=incident_id, query=request.query, total_evidence=len(documents),
                              results=[EvidenceHit(id=h.document.id, text=h.document.text, source=h.document.source,
                                                   metadata=h.document.metadata, bm25_score=h.bm25_score,
                                                   vector_score=h.vector_score, rrf_score=h.rrf_score,
                                                   rerank_score=h.rerank_score) for h in hits])
    return router
