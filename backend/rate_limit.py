from fastapi import HTTPException
from redis.exceptions import RedisError

from cache import redis_client


# Atomic Redis counter and expiration
RATE_LIMIT_SCRIPT = """
local count = redis.call('INCR', KEYS[1])

if count == 1 then
    redis.call('EXPIRE', KEYS[1], ARGV[1])
end

return {count, redis.call('TTL', KEYS[1])}
"""


def check_rate_limit(
    scope_key: str,
    limit: int = 5,
    window_seconds: int = 60
):

    if limit < 1 or window_seconds < 1:
        raise ValueError("Invalid rate limit configuration")

    key = f"rootscope:rate:{scope_key}"

    try:

        count, ttl = redis_client.eval(
            RATE_LIMIT_SCRIPT,
            1,
            key,
            window_seconds
        )

    except RedisError:

        raise HTTPException(
            status_code=503,
            detail="Rate limiter temporarily unavailable"
        )


    if count > limit:

        raise HTTPException(
            status_code=429,
            detail="Too many requests",

            headers={
                "Retry-After": str(max(1, ttl))
            }
        )

    return count

def get_rate_limiter():
    """Injectable dependency; production uses the atomic Redis limiter."""
    return check_rate_limit
