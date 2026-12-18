"""Day 3 contracts: model output is untrusted; server owns provenance."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

class Hypothesis(StrictModel):
    cause: str = Field(min_length=1, max_length=300)
    evidence_ids: list[str] = Field(min_length=1, max_length=10)
    counterevidence_ids: list[str] = Field(max_length=10)
    verification: str = Field(min_length=1, max_length=500)

class ModelAnalysis(StrictModel):
    # List order is the model's provisional ranking, not a probability.
    status: Literal["needs_verification", "insufficient_evidence"]
    summary: str = Field(min_length=1, max_length=600)
    hypotheses: list[Hypothesis] = Field(max_length=3)
    missing_evidence: list[str] = Field(max_length=6)
    recommended_checks: list[str] = Field(max_length=6)
    risk_level: Literal["low", "medium", "high", "unknown"]

    @model_validator(mode="after")
    def check_status(self):
        # Do not present unsupported hypotheses alongside an abstention.
        if self.status == "insufficient_evidence" and self.hypotheses:
            raise ValueError("abstention cannot contain hypotheses")
        if self.status == "needs_verification" and not self.hypotheses:
            raise ValueError("a finding needs at least one hypothesis")
        if self.status == "insufficient_evidence" and not self.missing_evidence:
            raise ValueError("explain what evidence is missing")
        return self

class EvidenceSource(StrictModel):
    id: str
    source: Literal["log", "runbook"]
    excerpt: str
    # Only selected, redacted metadata is sent to the provider.
    metadata: dict[str, str | None]

class InvestigationResponse(ModelAnalysis):
    # This metadata comes from the server, never from the model.
    incident_id: str
    analysis_id: str
    created_at: str
    model_id: str | None
    prompt_version: str
    evidence: list[EvidenceSource]
