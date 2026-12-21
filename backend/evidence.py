"""Convert incident logs and reference runbooks into searchable evidence."""
from dataclasses import dataclass, field
from typing import Any, Iterable


@dataclass(frozen=True)
class EvidenceDocument:
    id: str
    text: str
    source: str
    metadata: dict[str, Any] = field(default_factory=dict)


# These are illustrative troubleshooting guides, not actual incident facts.
RUNBOOKS = (
    EvidenceDocument("runbook:database-pool", "DB_CONN_TIMEOUT database connection timeout can occur when the database connection pool is exhausted. Check active connections, pool limits, slow queries and connection leaks before changing capacity.", "runbook", {"topic": "database", "kind": "reference"}),
    EvidenceDocument("runbook:redis", "REDIS_TIMEOUT cache requests may fail because Redis is unavailable, overloaded, or the network is slow. Inspect Redis latency, memory, connection count and network health.", "runbook", {"topic": "redis", "kind": "reference"}),
    EvidenceDocument("runbook:auth", "HTTP_401 authentication failures may be caused by expired tokens, invalid JWT signatures or missing credentials. Check token expiry, signing configuration and clock skew.", "runbook", {"topic": "auth", "kind": "reference"}),
    EvidenceDocument("runbook:gateway", "HTTP_503 upstream service unavailable may indicate unhealthy service instances, readiness failures or overload. Check upstream health, deployment events and request latency.", "runbook", {"topic": "gateway", "kind": "reference"}),
)


def build_evidence(log_entries: Iterable[Any], runbooks=RUNBOOKS) -> list[EvidenceDocument]:
    """Accept Day 1 Pydantic LogEntry objects or equivalent dictionaries.

    Each log is one evidence chunk. Preserve IDs and metadata for citations.
    Split unusually long messages into bounded, overlapping chunks.
    """
    documents = []
    for entry in log_entries:
        log = entry.model_dump(mode="json") if hasattr(entry, "model_dump") else dict(entry)
        timestamp = log.get("timestamp")
        if hasattr(timestamp, "isoformat"):
            timestamp = timestamp.isoformat()
        metadata = {"log_id": str(log["id"]), "incident_id": str(log["incident_id"]),
                    "timestamp": timestamp, "service": log["service"],
                    "level": log["level"], "trace_id": log.get("trace_id"), "kind": "observed"}
        if log.get("organization_id") is not None:
            metadata["organization_id"] = str(log["organization_id"])
        # Small chunks help reduce truncation in embedding and reranking models.
        message = str(log["message"])
        parts = [message[i:i+700] for i in range(0, len(message), 600) if i == 0 or i+100 < len(message)] or [""]
        for index, part in enumerate(parts):
            doc_id = f'log:{log["id"]}' + (f":{index}" if len(parts) > 1 else "")
            text = f'{log["level"]} {log["service"]}: {part}'
            documents.append(EvidenceDocument(doc_id, text, "log", {**metadata, "chunk": index}))
    # Copy reference metadata so requests do not share mutable dictionaries.
    documents.extend(EvidenceDocument(d.id, d.text, d.source, dict(d.metadata)) for d in runbooks)
    return documents
