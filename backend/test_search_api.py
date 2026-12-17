"""Deterministic tests: no downloads, API keys or neural models needed."""
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from retrieval import HybridRetriever
from search_api import create_search_router, get_retriever_factory


class FakeDense:
    def search(self, query, documents, top_k):
        return [(d.id, 0.5) for d in documents[:top_k]]


class FakeReranker:
    def score(self, query, documents):
        return [1.0 if d.source == "log" else 0.1 for d in documents]


def fake_factory():
    return lambda: HybridRetriever(FakeDense(), FakeReranker())


def make_log(incident_id):
    return {"id": "L-"+incident_id, "incident_id": incident_id, "timestamp": "2026-12-09T10:00:03Z", "service": "payment-service", "level": "ERROR", "message": "DB_CONN_TIMEOUT", "trace_id": "T1"}


@pytest.fixture
def client():
    app = FastAPI()
    def get_logs(incident_id):
        if incident_id not in {"I1", "I2"}:
            raise HTTPException(404, "Incident not found")
        return [make_log(incident_id)]
    app.include_router(create_search_router(get_logs))
    app.dependency_overrides[get_retriever_factory] = fake_factory
    with TestClient(app) as client:
        yield client


def test_search_returns_source_and_scores(client):
    response = client.post("/incidents/I1/search", json={"query":"DB_CONN_TIMEOUT", "top_k":2})
    assert response.status_code == 200
    data = response.json()
    assert data["incident_id"] == "I1"
    assert data["total_evidence"] == 5
    assert data["results"][0]["id"] == "log:L-I1"
    assert data["results"][0]["metadata"]["trace_id"] == "T1"
    assert data["results"][0]["rerank_score"] == 1.0


def test_incident_isolation(client):
    data = client.post("/incidents/I2/search", json={"query":"timeout"}).json()
    assert {d["metadata"]["incident_id"] for d in data["results"] if d["source"] == "log"} == {"I2"}


def test_unknown_incident(client):
    assert client.post("/incidents/missing/search", json={"query":"timeout"}).status_code == 404


@pytest.mark.parametrize("payload", [{"query":"   "}, {"query":""}, {"query":"x", "top_k":0}, {"query":"x", "top_k":5, "candidate_k":2}])
def test_invalid_request(client, payload):
    assert client.post("/incidents/I1/search", json=payload).status_code == 422


def test_rerank_off(client):
    data = client.post("/incidents/I1/search", json={"query":"timeout", "rerank":False}).json()
    assert all(d["rerank_score"] is None for d in data["results"])


def test_actual_day1_integration():
    # This runs once the files are copied into the existing Day 1 backend.
    main = pytest.importorskip("main", reason="copy into Day 1 backend to run full integration")
    previous = main.app.dependency_overrides.copy()
    main.app.dependency_overrides[get_retriever_factory] = fake_factory
    try:
        with TestClient(main.app) as client:
            created = client.post("/incidents", json={"title":"Payment timeout", "service":"payment-service", "severity":"high"})
            assert created.status_code == 201
            incident_id = created.json()["id"]
            response = client.post(f"/incidents/{incident_id}/logs/raw", json={"raw_log":"2026-12-09T10:00:03Z ERROR payment-service DB_CONN_TIMEOUT", "trace_id":"T1"})
            assert response.status_code == 201
            search = client.post(f"/incidents/{incident_id}/search", json={"query":"DB_CONN_TIMEOUT"})
            assert search.status_code == 200
            assert search.json()["results"][0]["metadata"]["log_id"] == response.json()["id"]
    finally:
        main.app.dependency_overrides = previous
        if "incident_id" in locals():
            main.incidents.pop(incident_id, None)
            main.logs.pop(incident_id, None)
