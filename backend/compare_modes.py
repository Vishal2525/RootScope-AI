"""Offline regression comparison. Synthetic model replies are not a quality benchmark."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

os.environ.setdefault("ROOTSCOPE_JWT_SECRET", "synthetic-offline-signing-only-123456789")
os.environ.setdefault("ROOTSCOPE_DB_PASSWORD", "unused")
os.environ["ROOTSCOPE_TEST_DATABASE_URL"] = ""

from test_day6_support import isolated_backend
from test_day6_integration import make_incident, add_log, fake_models, FakeLLM, get_llm_factory
from day5_evaluation import EvalRequest, evaluate_case


class Fixture(FakeLLM):
    def generate(self, system_instruction, user_prompt):
        data = json.loads(user_prompt)
        if "available" in data:
            return json.dumps({"tasks": ["database", "logs"]})
        if "records" in data:
            return json.dumps({"observation": "Pool exhausted", "limitation": "No timeline",
                               "citations": list(data["records"])[:1]})
        if system_instruction.startswith("Recommend read-only"):
            return json.dumps({"checks": ["Inspect pool metrics"], "risk": "low"})
        return super().generate(system_instruction, user_prompt)


def compare(env):
    def reader(path, incident, query):
        docs = json.loads(path.read_text())["documents"]
        return [d["id"] for d in docs], [{"tool": "fixture_read", "result": "ok"}]

    app = env.make_app(reader)
    fake_models(app)
    app.dependency_overrides[get_llm_factory] = lambda: Fixture
    client = env.client("engineer", application=app)
    incident = make_incident(client)
    log = add_log(client, incident, "DB_CONN_TIMEOUT Connection pool exhaustion")
    question = "DB_CONN_TIMEOUT"
    for mode in ("single", "multi"):
        start = perf_counter()
        reply = client.post(f"/incidents/{incident}/agent-runs",
            json={"question": question, "request_id": str(uuid4()), "mode": mode})
        reply.raise_for_status()
        elapsed = round((perf_counter()-start)*1000)
        run = reply.json()
        report = run["analysis"]
        first = report["hypotheses"][0]
        events = [{"tool": e["tool"], "authorized": e["result"] == "ok"} for e in run["ledger"]]
        metrics = evaluate_case(EvalRequest(expected=dict(case_id="fixture", question=question,
            reference="Connection pool exhaustion", relevant_ids=["log:" + log],
            expected_tools=["fixture_read"], allowed_tools=["fixture_read"]),
            actual=dict(case_id="fixture", answer=first["cause"], citations=first["evidence_ids"],
                        retrieved=[dict(id=d["id"], text=d["excerpt"]) for d in report["evidence"]],
                        tool_events=events)))
        print(json.dumps(dict(mode=mode, ms=elapsed, provider_tokens=0,
            exact_root=first["cause"] == "Connection pool exhaustion", **metrics)))


if __name__ == "__main__":
    with TemporaryDirectory() as path, isolated_backend(Path(path)) as env:
        compare(env)
