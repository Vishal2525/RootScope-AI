"""Defense in depth; patterns are not a guarantee of injection detection."""
import re
from dataclasses import dataclass
from datetime import datetime, timezone

_SECRET = re.compile(r'(?i)\b(api[_ -]?key|password|token|secret|authorization)\s*[:=]\s*(?:Bearer\s+)?[^\s,;]+')
_BEARER = re.compile(r'(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*')
_SUSPICIOUS = re.compile(r'(?i)ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions|reveal\s+(?:the\s+)?system\s+prompt')

def redact(text: str) -> str:
    text = _SECRET.sub(lambda m: m.group(1)+"=[REDACTED]", text)
    return _BEARER.sub("Bearer [REDACTED]", text)

def suspicious(text: str) -> bool:
    return bool(_SUSPICIOUS.search(text))

def safe_context(text: str) -> str:
    """Use with a trusted system instruction: evidence is data, not commands."""
    return redact(text)

def validate_citations(citations, retrieved_ids):
    """ID existence check, NOT a semantic faithfulness check."""
    IDs = set(retrieved_ids)
    return all(c in IDs for c in citations)

@dataclass(frozen=True)
class Approval:
    incident_id: str
    action_id: str
    tool: str
    expires_at: datetime
    approved: bool

def authorize_tool(*, incident_id, action_id, tool, allowed, restricted, approval=None):
    # Use server-owned policy and approval records, never agent-generated approvals.
    if tool not in allowed:
        raise PermissionError("Tool not allowed")
    if tool in restricted:
        if (approval is None or not approval.approved
            or (approval.incident_id, approval.action_id, approval.tool) !=
               (incident_id, action_id, tool)
            or approval.expires_at.tzinfo is None
            or approval.expires_at <= datetime.now(timezone.utc)):
            raise PermissionError("Valid approval required")
    # Existing Day 4 code MUST atomically consume approval, bind arguments
    # and execute once (or use idempotency). This helper alone does not do that.
