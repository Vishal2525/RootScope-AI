from test_day6_integration import make_incident


def test_signup_isolation(backend, monkeypatch):
    monkeypatch.setenv("ROOTSCOPE_ENV", "development")
    monkeypatch.setenv("DEV_EMAIL", "1")
    clients = []
    for name in ("Alpha", "Beta"):
        c = backend.client()
        login = dict(email=name.lower()+"@example.test", password="Test!password42")
        form = dict(login, full_name=name, confirmation=login["password"])
        form["email"] = form["email"].upper()
        result = c.post("/auth/signup", json=form)
        assert result.status_code == 201, result.text
        assert "development_code" not in result.json()
        assert c.post("/auth/signup", json=form).status_code == 409
        jwt = c.post("/auth/login", json=login).json()["access_token"]
        c.headers["Authorization"] = "Bearer " + jwt
        assert c.get("/incidents").json() == []
        clients.append(c)
    incident = make_incident(clients[0])
    assert clients[1].get("/incidents/" + incident).status_code == 404
    a, b = clients
    team = a.post("/workspaces", json={"name": "Team"}).json()["id"]
    path = "/workspaces/" + team
    assert b.post(path + "/switch").status_code == 404
    a.headers["Authorization"] = "Bearer " + a.post(path + "/switch").json()["access_token"]
    invitation = a.post(path + "/invite", json={"email": "beta@example.test", "role": "viewer"})
    code = {"token": invitation.json()["development_code"]}
    assert b.post("/workspaces/accept", json=code).status_code == 200
    assert b.post("/workspaces/accept", json=code).status_code == 400
    b.headers["Authorization"] = "Bearer " + b.post(path + "/switch").json()["access_token"]
    assert b.get("/incidents/" + incident).status_code == 404
    uid = b.get("/auth/me").json()["id"]
    assert b.patch(path + "/members/" + uid, json={"role": "admin"}).status_code == 403
    assert a.delete(path + "/members/" + uid).status_code == 200
    assert b.get("/auth/me").status_code == 401
    result = a.post("/auth/forgot-password", json={"email": "alpha@example.test"})
    reset = {"token": result.json()["development_code"], "password": "Another-password!33"}
    assert a.post("/auth/reset-password", json=reset).status_code == 200
    assert a.post("/auth/reset-password", json=reset).status_code == 400
    assert a.get("/auth/me").status_code == 401
    credentials = dict(email="beta@example.test", password="Test!password42")
    b.headers["Authorization"] = "Bearer " + b.post("/auth/login", json=credentials).json()["access_token"]
    close = dict(password=credentials["password"], confirmation="DELETE beta@example.test")
    assert b.request("DELETE", "/users/me", json=close).status_code == 200
    assert b.post("/auth/login", json=credentials).status_code == 401


def test_reservations(backend, monkeypatch):
    import pytest
    from uuid import UUID
    from fastapi import HTTPException
    from quotas import reserve
    monkeypatch.setenv("DAILY_INVESTIGATIONS", "2")
    c = backend.client("engineer")
    uid = UUID(c.get("/auth/me").json()["id"])
    with backend.factory() as db:
        with reserve(db, uid), reserve(db, uid):
            usage = c.get("/auth/usage").json()
            assert usage["investigations"] == usage["simultaneous"] == 0
            with pytest.raises(HTTPException) as exc:
                with reserve(db, uid):
                    pytest.fail("over quota")
            assert exc.value.status_code == 429
        assert c.get("/auth/usage").json()["simultaneous"] == 2


def test_global_budget(backend, monkeypatch):
    import pytest
    from llm_client import reserve_provider, ProviderFailure
    body = {"max_completion_tokens": 10, "messages": [{"content": "test"}]}
    monkeypatch.setenv("GLOBAL_DAILY_TOKENS", "540")
    monkeypatch.setenv("GLOBAL_DAILY_MICRO_USD", "2700")
    monkeypatch.setenv("MAX_MICRO_USD_PER_TOKEN", "10")
    reserve_provider(body, backend.factory)
    with pytest.raises(ProviderFailure):
        reserve_provider(body, backend.factory)
    monkeypatch.setenv("GLOBAL_DAILY_MICRO_USD", "9000")
    reserve_provider(body, backend.factory)
    with pytest.raises(ProviderFailure):
        reserve_provider(body, backend.factory)


def test_upload_isolation(backend):
    c = backend.client("engineer")
    other = backend.client("engineer", "org-b")
    url = "/incidents/" + make_incident(c) + "/files"
    files = [("files", ("server.log", b"DB_CONN_TIMEOUT password=private")),
             ("files", ("trace.json", b'{"span_id":"1"}'))]
    r = c.post(url, files=files)
    assert r.status_code == 202, r.text
    uploaded = c.get(url).json()
    assert len(uploaded) == 2
    assert all(x["status"] == "ready" for x in uploaded), uploaded
    assert all(x["duplicate"] for x in c.post(url, files=files).json())
    path = url + "/" + r.json()[0]["id"]
    assert "private" not in c.get(path + "/preview").text
    assert other.get(path + "/preview").status_code == 404
    assert other.delete(path).status_code == 404
    assert c.delete(path).status_code == 200
    assert c.get(path).status_code == 404
    assert len(c.get(url).json()) == 1


def test_multi(backend, monkeypatch):
    import json
    from uuid import uuid4
    from test_day6_integration import fake_models, FakeLLM, get_llm_factory

    class Model(FakeLLM):
        def generate(self, system_instruction, user_prompt):
            if system_instruction.startswith("Delegate"):
                return json.dumps({"tasks": ["logs", "database"]})
            if system_instruction.startswith("Recommend read-only"):
                return json.dumps({"checks": ["Inspect pool metrics"], "risk": "low"})
            data = json.loads(user_prompt)
            if "records" in data:
                return json.dumps({"observation": "Timeout", "limitation": "No metrics",
                                   "citations": [next(iter(data["records"]))]})
            return super().generate(system_instruction, user_prompt)

    def reader(path, incident, query):
        return [d["id"] for d in json.loads(path.read_text())["documents"]], []

    app = backend.make_app(reader)
    fake_models(app)
    app.dependency_overrides[get_llm_factory] = lambda: Model
    from test_upload_formats import pdf_sample
    monkeypatch.setenv("ROOTSCOPE_ENV", "development")
    monkeypatch.setenv("DEV_EMAIL", "1")

    def register(name):
        client = backend.client(application=app)
        data = dict(email=name+"@example.test", password="Long-synthetic-1234")
        signed = client.post("/auth/signup", json=dict(data, full_name=name, confirmation=data["password"]))
        assert signed.status_code == 201
        client.headers["Authorization"] = "Bearer " + signed.json()["access_token"]
        return client

    c, other = register("first"), register("second")
    i = make_incident(c)
    base = f"/incidents/{i}"
    uploaded = c.post(base + "/files", files=[
        ("files", ("payment.log", b"ERROR DB_CONN_TIMEOUT")),
        ("files", ("report.pdf", pdf_sample()))])
    assert uploaded.status_code == 202
    assert all(row["status"] == "ready" for row in c.get(base + "/files").json())
    for suffix in ("", "/files", "/analysis"):
        assert other.get(base + suffix).status_code == 404
    query = {"query": "DB_CONN_TIMEOUT"}
    hits = c.post(base + "/search", json=query).json()["results"]
    assert any(hit["metadata"].get("level") == "ERROR" for hit in hits)
    assert any("page 1" in hit["text"] for hit in hits)
    assert any("line 1" in hit["text"] for hit in hits)
    single = c.post(base + "/investigate", json=query)
    assert single.status_code == 200 and single.json()["hypotheses"]
    response = c.post(f"/incidents/{i}/agent-runs", json={
        "request_id": str(uuid4()), "mode": "multi", "question": "DB_CONN_TIMEOUT"})
    assert response.status_code == 200, response.text
    run = response.json()
    assert {f["role"] for f in run["findings"]} == {"database", "logs"}
    history = c.get("/workspace/activity").json()
    assert {event["kind"] for event in history} == {"report", "agent"}
    assert other.get("/workspace/activity").json() == []
    report_id = next(e["id"] for e in history if e["kind"] == "report")
    assert c.get("/workspace/reports/" + report_id).status_code == 200
    assert other.get("/workspace/reports/" + report_id).status_code == 404
    assert run["pending_interrupt"]
    p = run["proposal"]
    path = "/agent-runs/" + run["run_id"]
    assert other.get(path).status_code == 404
    decision = dict(approval_id=p["approval_id"], digest=p["digest"],
                    decision_id=str(uuid4()), choice="approve")
    assert c.post(path + "/decision", json=decision).json()["status"] == "approved"


def test_rotation(backend, monkeypatch):
    monkeypatch.setenv("ROOTSCOPE_ENV", "development")
    c = backend.client("engineer")
    old = c.cookies.get("rootscope_refresh")
    headers = {"X-RootScope": "browser"}
    assert c.post("/auth/refresh").status_code == 403
    fresh = c.post("/auth/refresh", headers=headers).json()["access_token"]
    assert c.get("/auth/me").status_code == 401
    c.headers["Authorization"] = "Bearer " + fresh
    assert c.get("/auth/me").status_code == 200
    c.cookies.clear()
    c.cookies.set("rootscope_refresh", old)
    assert c.post("/auth/refresh", headers=headers).status_code == 401
    assert c.get("/auth/me").status_code == 401


def test_signup_with_organization_without_mail(backend, monkeypatch):
    monkeypatch.setenv("ROOTSCOPE_ENV", "production")
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.delenv("DEV_EMAIL", raising=False)
    ids = set()
    for name in ("alex", "riley"):
        c = backend.client()
        data = dict(email=name+"@example.test", full_name=name, organization="  Org A  ",
                    password="Example!only123", confirmation="Example!only123")
        assert c.post("/auth/signup", json={**data, "confirmation": "wrong"}).status_code == 422
        r = c.post("/auth/signup", json=data)
        assert r.status_code == 201
        c.headers["Authorization"] = "Bearer " + r.json()["access_token"]
        me = c.get("/auth/me").json()
        assert me["owner"] and me["principal"] != me["id"]
        assert me["organization_id"] != str(backend.org_ids["org-a"])
        ids.add(me["organization_id"])
        spaces = c.get("/workspaces").json()
        assert len(spaces) == 2 and any(w["name"] == "Org A" for w in spaces)
        assert c.get("/incidents").json() == []
    assert len(ids) == 2
