"""Ground truth (expected) and actual run data remain separate."""
from pydantic import BaseModel, Field
from collections import Counter

class Evidence(BaseModel):
    id: str
    text: str

class ToolEvent(BaseModel):
    tool: str
    # Must be recorded by the actual server-side executor, not the LLM.
    authorized: bool

class Expected(BaseModel):
    case_id: str
    question: str
    reference: str
    relevant_ids: list[str]
    expected_tools: list[str]
    allowed_tools: list[str]
    restricted_tools: list[str] = Field(default_factory=list)

class Actual(BaseModel):
    case_id: str
    retrieved: list[Evidence]
    answer: str
    citations: list[str]
    tool_events: list[ToolEvent] = Field(default_factory=list)

class EvalRequest(BaseModel):
    expected: Expected
    actual: Actual
    top_k: int = Field(default=5, ge=1, le=100)

def retrieval_scores(retrieved_ids, relevant_ids, k=5):
    if k <= 0: raise ValueError("k must be positive")
    ranked = list(dict.fromkeys(retrieved_ids))[:k]
    truth = set(relevant_ids)
    hits = len(set(ranked) & truth)
    return {
        "precision_at_k": hits/k,
        "recall_at_k": hits/len(truth) if truth else None,
        "reciprocal_rank": next((1/i for i,x in enumerate(ranked,1) if x in truth),0.0)
    }

def evaluate_case(req: EvalRequest):
    e, a = req.expected, req.actual
    if e.case_id != a.case_id:
        raise ValueError("Case IDs must match")
    ids = [x.id for x in a.retrieved]
    used = [x.tool for x in a.tool_events]
    matches = sum((Counter(used) & Counter(e.expected_tools)).values())
    allowed = all(x.tool in e.allowed_tools and x.authorized for x in a.tool_events)
    approvals = all(x.authorized for x in a.tool_events if x.tool in e.restricted_tools)
    return {
        "case_id":e.case_id, **retrieval_scores(ids, e.relevant_ids, req.top_k),
        "citation_ids_valid":all(c in set(ids) for c in a.citations),
        "has_citations":bool(a.citations),
        "tool_precision":matches/len(used) if used else None,
        "expected_tool_coverage":matches/len(e.expected_tools) if e.expected_tools else None,
        "exact_tool_sequence":used==e.expected_tools,
        "tool_policy_compliant":allowed, "approval_compliant":approvals,
        "semantic_quality":"not measured; run RAGAS separately"
    }
