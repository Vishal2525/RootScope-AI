from typing import Literal
from typing_extensions import TypedDict, NotRequired
from langgraph.graph import StateGraph, START, END

MAX_ATTEMPTS = 3

class InvestigationState(TypedDict):
    incident_id: str
    evidence_batches: list[list[str]]
    evidence: list[str]
    attempts: int
    status: NotRequired[
        Literal["insufficient_evidence", "needs_verification"]
    ]
    report: NotRequired[str]

def retrieve_evidence(state):
    attempt = state["attempts"]
    batches = state["evidence_batches"]
    new = batches[attempt] if attempt < len(batches) else []
    # Preserve previous observations and deduplicate.
    merged = list(dict.fromkeys(state["evidence"] + new))
    print(f"Retrieval attempt: {attempt + 1}: {merged}")
    return {"evidence": merged, "attempts": attempt + 1}

def analyze_evidence(state):
    text = " ".join(state["evidence"]).lower()
    # Synthetic rule, not causal proof or production heuristic.
    status = ("needs_verification"
              if "timeout" in text and "pool exhausted" in text
              else "insufficient_evidence")
    print(f"Analysis status: {status}")
    return {"status": status}

def decide_next_step(state) -> Literal[
    "propose_plan", "partial_report", "retrieve"
]:
    if state["status"] == "needs_verification":
        return "propose_plan"
    if state["attempts"] >= MAX_ATTEMPTS:
        return "partial_report"
    return "retrieve"

def propose_plan(state):
    return {"report": "Possible pool issue; verify connection metrics."}

def partial_report(state):
    return {"report": f"Insufficient evidence after {state['attempts']} attempts."}

builder = StateGraph(InvestigationState)
builder.add_node("retrieve", retrieve_evidence)
builder.add_node("analyze", analyze_evidence)
builder.add_node("propose_plan", propose_plan)
builder.add_node("partial_report", partial_report)
builder.add_edge(START, "retrieve")
builder.add_edge("retrieve", "analyze")
builder.add_conditional_edges("analyze", decide_next_step, {
    "retrieve": "retrieve",
    "propose_plan": "propose_plan",
    "partial_report": "partial_report"
})
builder.add_edge("propose_plan", END)
builder.add_edge("partial_report", END)
graph = builder.compile()

if __name__ == "__main__":
    result = graph.invoke({
        "incident_id": "INC-101",
        "evidence_batches": [
            ["HTTP 500 error"],
            ["Database connection timeout", "Connection pool exhausted"]
        ],
        "evidence": [],
        "attempts": 0
    }, config={"recursion_limit": 20})
    print(result["report"])
