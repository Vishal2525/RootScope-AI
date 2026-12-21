"""End-to-end security and persistence regressions with real JWT/ORM."""
from uuid import uuid4
import json
import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from db_models import Approval, LogRecord, User, Incident, Investigation
from search_api import get_retriever_factory
from investigation_api import get_llm_factory
from retrieval import HybridRetriever
from test_investigation import FakeDense, FakeReranker, FakeLLM
from rate_limit import get_rate_limiter, check_rate_limit
from fastapi import HTTPException
from day5_observability import tenant_observation, span


def make_incident(client):
    r = client.post("/incidents", json={"title":"Payment timeout", "service":"payment", "severity":"high"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def add_log(c, i, message="DB_CONN_TIMEOUT"):
    r = c.post(f"/incidents/{i}/logs/raw", json={"raw_log":f"2026-12-09T10:00:03Z ERROR payment-service {message}", "trace_id":"T1"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def fake_models(app):
    app.dependency_overrides[get_retriever_factory] = lambda: lambda: HybridRetriever(FakeDense(), FakeReranker())
    app.dependency_overrides[get_llm_factory] = lambda: FakeLLM


def test_login_and_live_role(backend):
    c = backend.client()
    assert c.get("/incidents").status_code == 401
    assert c.post("/auth/login", json={"organization_slug":"org-a","email":"engineer@example.test","password":"bad"}).status_code == 401
    c = backend.client("engineer")
    identity = c.get("/auth/me").json()
    assert identity["role"] == "engineer"
    with backend.factory.begin() as db:
        user = db.scalar(select(User).where(User.email == identity["email"], User.organization_id == backend.org_ids["org-a"]))
        user.role = "viewer"
    assert c.post("/incidents", json={"title":"Payment timeout","service":"payment","severity":"high"}).status_code == 403
    c.headers["Authorization"] += "tampered"
    assert c.get("/incidents").status_code == 401


def test_crud_cache_and_restart(backend):
    a = backend.client("engineer")
    i = make_incident(a)
    add_log(a, i)
    path = f"/incidents/{i}"
    assert a.get(path).status_code == 200
    assert len(backend.cache.data) == 1
    assert a.patch(path, json={"description":"updated"}).status_code == 200
    assert not backend.cache.data
    b = backend.client("engineer", application=backend.make_app())
    assert b.get(path).json()["description"] == "updated"
    assert len(b.get(path + "/logs").json()) == 1
    assert len(b.get(path + "/traces").json()["T1"]) == 1


def test_tenant_scope_all_endpoints(backend):
    fake_models(backend.app)
    a = backend.client("engineer")
    b = backend.client("admin", "org-b")
    i = make_incident(a)
    add_log(a, i, "DB_CONN_TIMEOUT PRIVATE_A")
    path = f"/incidents/{i}"
    assert a.get(path).status_code == 200  # Prime cached object.
    assert b.get("/incidents").json() == []
    for suffix in ("", "/logs", "/traces", "/analysis", "/evidence"):
        assert b.get(path + suffix).status_code == 404
    assert b.patch(path, json={"description":"foreign"}).status_code == 404
    assert b.post(path + "/logs/raw", json={"raw_log":"BAD"}).status_code == 404
    for suffix in ("/search", "/investigate"):
        assert b.post(path + suffix, json={"query":"timeout"}).status_code == 404
    assert b.post(path + "/agent-runs", json={"request_id":str(uuid4()),"question":"timeout"}).status_code == 404
    mine = make_incident(b)
    add_log(b, mine, "DB_CONN_TIMEOUT PRIVATE_B")
    response = b.post(f"/incidents/{mine}/search", json={"query":"timeout"})
    assert response.status_code == 200
    assert "PRIVATE_A" not in response.text
    assert "PRIVATE_B" in response.text


def test_investigation_persists(backend):
    fake_models(backend.app)
    c = backend.client("engineer")
    i = make_incident(c)
    log_id = add_log(c, i)
    p = f"/incidents/{i}"
    r = c.post(p + "/investigate", json={"query":"DB_CONN_TIMEOUT"})
    assert r.status_code == 200, r.text
    assert r.json()["hypotheses"][0]["evidence_ids"] == ["log:" + log_id]
    fresh = backend.client("viewer", application=backend.make_app())
    assert fresh.get(p + "/analysis").json() == r.json()
    assert fresh.get(p + "/evidence").json() == r.json()["evidence"]
    assert fresh.post(p + "/investigate", json={"query":"timeout"}).status_code == 403


def test_foreign_key_rejects_cross_org_log(backend):
    i = make_incident(backend.client("engineer"))
    from datetime import datetime, timezone
    from uuid import UUID
    with backend.factory() as db:
        db.add(LogRecord(organization_id=backend.org_ids["org-b"], incident_id=UUID(i),
                         timestamp=datetime.now(timezone.utc), service="x", level="INFO", message="x"))
        with pytest.raises(IntegrityError):
            db.commit()


def mock_tools(path, incident_id, query):
    scope = json.loads(path.read_text())
    assert scope["incident_id"] == incident_id
    assert scope["organization_id"]
    ids = [d["id"] for d in scope["documents"]]
    return ids, [{"tool":"search_incident_logs", "result":"ok", "authorized":True}]


@pytest.mark.parametrize("choice,status",[("approve","approved"),("reject","rejected")])
def test_agent_restart_rbac_approval_audit(backend, choice, status):
    app = backend.make_app(mock_tools)
    fake_models(app)
    engineer = backend.client("engineer", application=app)
    i = make_incident(engineer)
    add_log(engineer, i)
    start_path = f"/incidents/{i}/agent-runs"
    request = {"request_id":str(uuid4()), "question":"DB_CONN_TIMEOUT"}
    r = engineer.post(start_path, json=request)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["status"] == "awaiting_review"
    assert engineer.post(start_path, json=request).json()["run_id"] == data["run_id"]
    path = f"/agent-runs/{data['run_id']}"
    app2 = backend.make_app(mock_tools)
    fake_models(app2)
    viewer = backend.client("viewer", application=app2)
    other = backend.client("admin","org-b", application=app2)
    admin = backend.client("admin", application=app2)
    assert viewer.get(path).json()["pending_interrupt"]
    assert other.get(path).status_code == 404
    proposal = data["proposal"]
    payload = {"approval_id":proposal["approval_id"],"digest":proposal["digest"],"decision_id":str(uuid4()),"choice":choice}
    assert viewer.post(path + "/decision", json=payload).status_code == 403
    assert other.post(path + "/decision", json=payload).status_code == 404
    assert admin.post(path + "/decision", json={**payload,"digest":"0"*64}).status_code == 409
    final = admin.post(path + "/decision", json=payload)
    assert final.status_code == 200, final.text
    assert final.json()["status"] == status
    assert final.json()["report"]["remediation_executed"] is False
    assert admin.post(path + "/decision", json=payload).json() == final.json()
    assert admin.post(path + "/decision", json={**payload,"decision_id":str(uuid4())}).status_code == 409
    with backend.factory() as db:
        rows = list(db.scalars(select(Approval)))
        assert len(rows) == 1
        assert rows[0].decision == status
        assert str(rows[0].actor_id) == admin.get("/auth/me").json()["id"]


def test_tenant_metrics_and_eval_authorization(backend):
    a = backend.client("admin")
    b = backend.client("admin","org-b")
    v = backend.client("viewer")
    with tenant_observation(backend.org_ids["org-a"]), span("org_a_only_test"):
        pass
    assert "org_a_only_test" in a.get("/day5/metrics").json()
    assert "org_a_only_test" not in b.get("/day5/metrics").json()
    assert v.get("/day5/metrics").status_code == 403


def test_rate_limited_endpoint(backend):
    c = backend.client("engineer")
    i = make_incident(c)
    def reject(*args):
        raise HTTPException(429,"Too many requests")
    backend.app.dependency_overrides[get_rate_limiter] = lambda: reject
    assert c.post(f"/incidents/{i}/search", json={"query":"timeout"}).status_code == 429


def test_redis_limiter_behavior(monkeypatch):
    import rate_limit
    from redis.exceptions import ConnectionError
    class RedisStub:
        def __init__(self):
            self.count = 0
        def eval(self, script, keys, key, window):
            assert "INCR" in script and "EXPIRE" in script
            assert keys == 1 and key == "rootscope:rate:test"
            assert window == 60
            self.count += 1
            return self.count, 45
    monkeypatch.setattr(rate_limit, "redis_client", RedisStub())
    assert check_rate_limit("test", 1, 60) == 1
    with pytest.raises(HTTPException) as caught:
        check_rate_limit("test", 1, 60)
    assert caught.value.status_code == 429
    assert caught.value.headers["Retry-After"] == "45"
    def unavailable(*args):
        raise ConnectionError("offline")
    monkeypatch.setattr(rate_limit.redis_client, "eval", unavailable)
    with pytest.raises(HTTPException) as caught:
        check_rate_limit("test", 1, 60)
    assert caught.value.status_code == 503


def test_real_redis_if_configured(monkeypatch):
    import os
    import redis
    import rate_limit
    from cache import RedisCache
    url = os.getenv("ROOTSCOPE_TEST_REDIS_URL")
    if not url:
        pytest.skip("Real Redis test is opt-in")
    client = redis.Redis.from_url(url, decode_responses=True, socket_timeout=2)
    namespace = "day6-test:" + uuid4().hex
    key = namespace + ":cache"
    monkeypatch.setattr(rate_limit, "redis_client", client)
    try:
        cache = RedisCache(client)
        assert cache.get_or_load(key, lambda: {"value":1}, 15) == {"value":1}
        assert cache.get_or_load(key, lambda: {"value":2}, 15) == {"value":1}
        cache.invalidate(key)
        assert cache.get_or_load(key, lambda: {"value":2}, 15) == {"value":2}
        assert check_rate_limit(namespace, 1, 60) == 1
        with pytest.raises(HTTPException) as caught:
            check_rate_limit(namespace, 1, 60)
        assert caught.value.status_code == 429
    finally:
        client.delete(key, "rootscope:rate:" + namespace)
        client.close()


def test_secure_agent_real_mcp(backend):
    # Real stdio MCP transport, synthetic incident and fake model only.
    fake_models(backend.app)
    c = backend.client("engineer")
    i = make_incident(c)
    add_log(c, i)
    r = c.post(f"/incidents/{i}/agent-runs", json={
        "request_id":str(uuid4()), "question":"DB_CONN_TIMEOUT"})
    assert r.status_code == 200, r.text
    state = r.json()
    assert state["status"] == "awaiting_review"
    assert any(event["tool"] == "search_incident_logs" and event["result"] == "ok"
               for event in state["ledger"])


def test_secure_evaluation_endpoint(backend):
    payload = {"expected":{"case_id":"synthetic-eval","question":"What failed?",
                            "reference":"Database timeout","relevant_ids":["log:1"],
                            "expected_tools":[],"allowed_tools":[]},
               "actual":{"case_id":"synthetic-eval","retrieved":[{"id":"log:1","text":"Database timeout"}],
                         "answer":"Database timeout","citations":["log:1"]},"top_k":1}
    viewer = backend.client("viewer")
    admin = backend.client("admin")
    assert viewer.post("/day5/evaluate",json=payload).status_code == 403
    result = admin.post("/day5/evaluate",json=payload)
    assert result.status_code == 200, result.text
    assert result.json()["recall_at_k"] == 1.0
