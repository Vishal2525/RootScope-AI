from typing_extensions import TypedDict, NotRequired
from langgraph.graph import StateGraph, START, END

class InvestigationState(TypedDict):
    incident_id: str
    logs: NotRequired[list[str]]
    analysis: NotRequired[str]
    report: NotRequired[str]

def collect_logs(state: InvestigationState):
    print(f"Collecting logs for {state['incident_id']}")
    # Synthetic observations; no live system is accessed.
    return {"logs": ["Database connection timeout",
                     "Payment transaction failed"]}

def analyze_logs(state: InvestigationState):
    print("Analyzing collected logs")
    if any("timeout" in log.lower() for log in state["logs"]):
        return {"analysis": "Possible database connectivity issue"}
    return {"analysis": "Insufficient evidence"}

def generate_report(state: InvestigationState):
    print("Generating incident report")
    return {"report": (
        f"Incident: {state['incident_id']}\n"
        f"Hypothesis: {state['analysis']}\n"
        "Status: Needs verification"
    )}

builder = StateGraph(InvestigationState)
builder.add_node("collect", collect_logs)
builder.add_node("analyze", analyze_logs)
builder.add_node("report", generate_report)
builder.add_edge(START, "collect")
builder.add_edge("collect", "analyze")
builder.add_edge("analyze", "report")
builder.add_edge("report", END)
graph = builder.compile()

if __name__ == "__main__":
    result = graph.invoke({"incident_id": "INC-101"})
    print(result["report"])
