"""Offline model tests; real LangGraph, SQLite, MCP and HTTP."""
from uuid import uuid4
from pathlib import Path
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from retrieval import HybridRetriever
from search_api import get_retriever_factory
from investigation_api import get_llm_factory
from test_investigation import FakeDense, FakeReranker, FakeLLM, log
from day4_api import create_day4_router
from day4_workflow import save_scope, scope_path
from day4_tools import collect_ids, ToolFailure


VIEW = {"Authorization": "Bearer test-view-token"}
APPROVER = {"Authorization": "Bearer test-approver-token"}


@pytest.fixture(autouse=True)
def secrets_for_test(monkeypatch):
    monkeypatch.setenv("ROOTSCOPE_DAY4_VIEW_TOKEN", "test-view-token")
    monkeypatch.setenv("ROOTSCOPE_DAY4_APPROVER_TOKEN", "test-approver-token")


def app_for(path, tool_reader=None):
    app = FastAPI()

    def get_logs(incident):
        if incident == "I1":
            return [log(incident="I1", log_id="L1")]
        if incident == "empty":
            return []
        raise HTTPException(404, "Incident not found")

    app.include_router(create_day4_router(
        get_logs, data_dir=path, tool_reader=tool_reader
    ))
    app.dependency_overrides[get_retriever_factory] = (
        lambda: lambda: HybridRetriever(FakeDense(), FakeReranker())
    )
    app.dependency_overrides[get_llm_factory] = lambda: FakeLLM
    return app


def start(client, incident="I1", request_id=None):
    return client.post(f"/incidents/{incident}/agent-runs", headers=VIEW,
                       json={"request_id": request_id or str(uuid4()),
                             "question": "DB_CONN_TIMEOUT"})


def decision(data, choice):
    p = data["proposal"]
    return {"approval_id": p["approval_id"], "digest": p["digest"],
            "choice": choice, "decision_id": str(uuid4())}


@pytest.mark.parametrize("choice,outcome", [
    ("approve", "approved"), ("reject", "rejected")
])
def test_restart_and_decision(tmp_path, choice, outcome):
    key = str(uuid4())
    with TestClient(app_for(tmp_path)) as c:
        r = start(c, request_id=key)
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["status"] == "awaiting_review"
        assert data["pending_interrupt"]
        assert start(c, request_id=key).json()["run_id"] == data["run_id"]
        assert start(c, "empty", key).status_code == 409
    # New app instance: new graph + saver, same on-disk SQLite database.
    with TestClient(app_for(tmp_path)) as c:
        path = f"/agent-runs/{data['run_id']}"
        assert c.get(path).status_code == 401
        assert c.get(path, headers=VIEW).json()["pending_interrupt"]
        payload = decision(data, choice)
        assert c.post(path + "/decision", headers=VIEW,
                      json=payload).status_code == 403
        bad = {**payload, "digest": "0" * 64}
        assert c.post(path + "/decision", headers=APPROVER,
                      json=bad).status_code == 409
        r = c.post(path + "/decision", headers=APPROVER, json=payload)
        assert r.status_code == 200, r.text
        final = r.json()
        assert final["status"] == outcome
        assert not final["pending_interrupt"]
        assert final["report"]["remediation_executed"] is False
        assert c.post(path + "/decision", headers=APPROVER,
                      json=payload).json() == final
        other = {**payload, "decision_id": str(uuid4())}
        assert c.post(path + "/decision", headers=APPROVER,
                      json=other).status_code == 409


def test_empty_evidence_stops(tmp_path):
    with TestClient(app_for(tmp_path)) as c:
        r = start(c, "empty")
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "partial_result"
        assert r.json()["attempts"] == 3


def test_mcp_failure_stops(tmp_path):
    def unavailable(*args):
        raise ToolFailure([{"tool": "search_incident_logs",
                            "result": "error"}])
    with TestClient(app_for(tmp_path, unavailable)) as c:
        data = start(c).json()
        assert data["attempts"] == 3
        assert data["status"] == "partial_result"
        assert len(data["ledger"]) == 3


def test_real_mcp_incident_scope(tmp_path):
    run = str(uuid4())
    save_scope(tmp_path, run, "I1", [
        log(incident="I1", log_id="L1"),
        log(incident="I2", log_id="L2")
    ])
    path = scope_path(tmp_path, run)
    ids, ledger = collect_ids(path, "I1", "DB_CONN_TIMEOUT")
    assert "log:L1" in ids and "log:L2" not in ids
    assert any(i.startswith("runbook:") for i in ids)
    assert len(ledger) == 2
    with pytest.raises(ToolFailure):
        collect_ids(path, "I2", "DB_CONN_TIMEOUT")


def test_expired_approval(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    import day4_api
    with TestClient(app_for(tmp_path)) as c:
        data = start(c).json()
        monkeypatch.setattr(day4_api, "now", lambda:
                            datetime.now(timezone.utc) + timedelta(hours=2))
        r = c.post(f"/agent-runs/{data['run_id']}/decision",
                   headers=APPROVER, json=decision(data, "approve"))
        assert r.status_code == 409
        assert "expired" in r.json()["detail"]
