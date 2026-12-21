"""Trace metadata only. Never log raw logs, prompts, tokens or exception text."""
import logging
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from time import perf_counter
from uuid import uuid4
from collections import deque
from threading import Lock

logger = logging.getLogger("rootscope.day5")
_current = ContextVar("rootscope_span", default=None)
_tenant = ContextVar("rootscope_tenant", default=None)
_lock = Lock()
_records = deque(maxlen=1000)

@contextmanager
def tenant_observation(organization_id):
    token = _tenant.set(str(organization_id))
    try:
        yield
    finally:
        _tenant.reset(token)

@dataclass(frozen=True)
class Span:
    trace_id: str
    span_id: str
    parent_id: str | None
    operation: str

@contextmanager
def span(operation: str):
    # Nested spans share a trace ID, even across async task boundaries.
    parent = _current.get()
    item = Span(parent.trace_id if parent else str(uuid4()), str(uuid4()),
                parent.span_id if parent else None, operation)
    token = _current.set(item)
    start = perf_counter()
    status = "success"
    try:
        yield item
    except BaseException:
        status = "failed"
        raise
    finally:
        _current.reset(token)
        row = {**item.__dict__, "duration_ms": round((perf_counter()-start)*1000, 2),
               "status": status}
        with _lock:
            _records.append({**row, "organization_id": _tenant.get()})
        logger.info("span=%s", row)

def snapshot():
    """Bounded recent process-local span records, not durable monitoring."""
    with _lock:
        return list(_records)

def metrics(organization_id=None):
    rows = snapshot()
    if organization_id is not None:
        rows = [r for r in rows if r.get("organization_id") == str(organization_id)]
    groups = {}
    for row in rows:
        groups.setdefault(row["operation"], []).append(row)
    return {name: {"count": len(g), "failures": sum(r["status"]=="failed" for r in g),
                   "mean_ms": round(sum(r["duration_ms"] for r in g)/len(g), 2)}
            for name, g in groups.items()}

def export_langsmith_summary():
    """Explicit opt-in. Export only operation aggregates, not trace payloads."""
    import os
    if os.getenv("ROOTSCOPE_LANGSMITH_EXPORT") != "true":
        raise RuntimeError("Set ROOTSCOPE_LANGSMITH_EXPORT=true to opt in")
    from langsmith import traceable, tracing_context
    @traceable(name="RootScope Day 5 metrics summary", run_type="chain")
    def send(summary):
        return summary
    with tracing_context(enabled=True):
        return send(metrics())
