"""Bounded retries for read-only/idempotent operations only."""
import asyncio
import random
import time
from typing import Callable

class TransientError(Exception):
    pass

def retry_read(fn: Callable, *, attempts=3, base=0.5, cap=4.0,
               retryable=(TransientError, TimeoutError), sleep=time.sleep):
    if attempts < 1 or base < 0 or cap < 0:
        raise ValueError("Invalid retry configuration")
    for n in range(attempts):
        try:
            return fn()
        except retryable:
            if n == attempts-1:
                raise
            sleep(random.uniform(0, min(cap, base*2**n)))

async def timeout_read(awaitable, seconds=10):
    # Cancellation is cooperative; use transport timeout as well.
    return await asyncio.wait_for(awaitable, timeout=seconds)

def investigate_with_fallback(primary, evidence_ids, *, fallback=None,
                              retryable=(TransientError, TimeoutError)):
    try:
        return {"status":"complete", "report":retry_read(primary, retryable=retryable)}
    except retryable:
        if fallback is not None:
            try:
                return {"status":"complete", "report":retry_read(fallback, retryable=retryable)}
            except retryable:
                pass
        return {"status":"partial", "report":None, "evidence_ids":list(evidence_ids),
                "reason":"Investigation temporarily unavailable; root cause not confirmed"}
