"""Run against YOUR running Day 6 API. Creates synthetic incidents and logs.

No LLM calls by default, no DB credentials, no token or password output.
Interactive restart verifies real persistence. Requires only Python stdlib.
"""
import argparse
from datetime import datetime, timezone
from getpass import getpass
import json
import sys
from urllib.request import Request, build_opener, ProxyHandler
from urllib.error import HTTPError, URLError
from uuid import uuid4

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--base-url", default="http://127.0.0.1:8000")
parser.add_argument("--org", default="rootscope")
parser.add_argument("--engineer", default="engineer@example.com")
parser.add_argument("--viewer", default="viewer@example.com")
parser.add_argument("--other-org", default="other-team")
parser.add_argument("--other-admin", default="admin@example.com")
parser.add_argument("--skip-restart", action="store_true", help="Skip actual restart and report it separately")
args = parser.parse_args()
BASE = args.base_url.rstrip("/")
if not BASE.startswith(("http://127.0.0.1:", "http://localhost:", "https://")):
    parser.error("Use loopback HTTP or HTTPS, not plaintext remote login.")
opener = build_opener(ProxyHandler({}))

def call(method, path, expected, token=None, payload=None):
    headers = {"Accept": "application/json"}
    data = None
    if token:
        headers["Authorization"] = "Bearer " + token
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    request = Request(BASE+path, data=data, headers=headers, method=method)
    try:
        with opener.open(request, timeout=180) as r:
            status, body = r.status, r.read()
    except HTTPError as e:
        status, body = e.code, e.read()
    except URLError as e:
        raise RuntimeError("Backend connection failed: "+str(e.reason)) from None
    if status != expected:
        raise AssertionError(f"{method} {path}: expected {expected}, got {status}. Inspect backend terminal.")
    return json.loads(body) if body else None

def login(org,email,role):
    password = getpass(f"Password for {email} ({org}, expected {role}): ")
    token = call("POST","/auth/login",200,payload={"organization_slug":org,"email":email,"password":password})["access_token"]
    me = call("GET","/auth/me",200,token)
    if me["role"] != role:
        raise AssertionError(f"{email}: expected role {role}, received {me['role']}")
    print(f"PASS: {role} authentication in {org}")
    return token,me

def verify():
    call("GET","/health",200)
    call("GET","/incidents",401)
    eng, em = login(args.org,args.engineer,"engineer")
    viewer, vm = login(args.org,args.viewer,"viewer")
    other, om = login(args.other_org,args.other_admin,"admin")
    assert em["organization_id"] == vm["organization_id"] != om["organization_id"], "Test users must be in two different organizations"
    tag = uuid4().hex[:8]
    cases = [
        ("Redis endpoint failure","checkout-service","REDIS_TIMEOUT connection refused"),
        ("Database pool exhaustion","payment-service","DB_CONN_TIMEOUT pool exhausted"),
        ("Payment provider timeout","gateway-service","HTTP_503 payment provider timeout"),
    ]
    records=[]
    for title,service,msg in cases:
        body={"title":f"[day7-{tag}] {title}","service":service,"severity":"high","description":"Synthetic integration fixture; safe to retain for demo."}
        inc=call("POST","/incidents",201,eng,body)
        path="/incidents/"+inc["id"]
        timestamp=datetime.now(timezone.utc).isoformat().replace("+00:00","Z")
        # Structured ingestion avoids ambiguity in raw parser's date grammar.
        log=call("POST",path+"/logs",201,eng,{"timestamp":timestamp,"service":service,"level":"ERROR","message":msg,"trace_id":"day7-"+tag})
        records.append((path,inc,log))
        assert call("GET",path,200,eng)["id"] == inc["id"]
        assert any(x["id"]==log["id"] for x in call("GET",path+"/logs",200,eng))
    print("PASS: 3 incident fixtures created and read")
    path,inc,log=records[1]
    call("PATCH",path,200,eng,{"description":"Day 7 verification: updated"})
    assert call("GET",path,200,eng)["description"]=="Day 7 verification: updated"
    print("PASS: description update / cache invalidation")
    assert call("GET",path,200,viewer)["id"]==inc["id"]
    call("POST","/incidents",403,viewer,{"title":"Forbidden test","service":"test","severity":"low"})
    call("POST",path+"/logs/raw",403,viewer,{"raw_log":"bad"})
    call("POST",path+"/investigate",403,viewer,{"query":"timeout"})
    call("POST",path+"/agent-runs",403,viewer,{"request_id":str(uuid4()),"question":"timeout"})
    print("PASS: viewer can read but cannot create, ingest, investigate or start agents")
    other_ids={x["id"] for x in call("GET","/incidents",200,other)}
    assert not any(i["id"] in other_ids for _,i,_ in records)
    for suffix in ("","/logs","/traces","/analysis","/evidence"):
        call("GET",path+suffix,404,other)
    call("PATCH",path,404,other,{"description":"should not update"})
    call("POST",path+"/search",404,other,{"query":"swapped tenant"})
    call("POST",path+"/investigate",404,other,{"query":"swapped tenant"})
    call("POST",path+"/agent-runs",404,other,{"request_id":str(uuid4()),"question":"swapped tenant"})
    print("PASS: cross-tenant list, direct reads, writes, RAG and agent access blocked")
    if args.skip_restart:
        print("SKIPPED: actual FastAPI restart; run without --skip-restart to complete persistence")
    else:
        print("\nIn the backend terminal: Ctrl+C, then python -m uvicorn main:app --reload")
        print("Keep PostgreSQL and Redis running. Use the same environment and JWT signing secret.")
        input("Press Enter after FastAPI is back up ... ")
        call("GET","/health",200)
        # Fresh login after restart eliminates expired JWT uncertainty.
        eng,_=login(args.org,args.engineer,"engineer")
        for path,inc,log in records:
            assert call("GET",path,200,eng)["id"]==inc["id"]
            assert any(x["id"]==log["id"] for x in call("GET",path+"/logs",200,eng))
        print("PASS: all 3 incidents and log IDs survived FastAPI restart")
    print("\nPASS: live non-LLM verification completed.")
    print("Synthetic fixtures retained. Complete the UI search / model / approval replay separately.")
    for _,i,_ in records: print(i["id"], i["title"])

try:
    verify()
except (AssertionError, RuntimeError, KeyError, ValueError) as e:
    print("FAIL:",e,file=sys.stderr)
    sys.exit(1)
