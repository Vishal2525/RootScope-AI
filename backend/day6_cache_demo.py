from uuid import uuid4
from fastapi import HTTPException

from cache import (
    cache,
    redis_client,
    incident_cache_key
)

from rate_limit import check_rate_limit


assert redis_client.ping()

print("PASS: Redis connected")


organization_id = uuid4()
incident_id = uuid4()

key = incident_cache_key(
    organization_id,
    incident_id
)


database_reads = 0


# Simulate a PostgreSQL loader
def load_from_database():

    global database_reads

    database_reads += 1

    return {
        "title": "Payment API failure",
        "status": "open"
    }


# First request: cache miss
cache.get_or_load(key, load_from_database)

assert database_reads == 1

print("PASS: Cache miss loaded data")


# Second request: cache hit
cache.get_or_load(key, load_from_database)

assert database_reads == 1

print("PASS: Cache hit avoided database reload")


# Verify TTL
assert 0 < redis_client.ttl(key) <= 60

print("PASS: Cache TTL configured")


# Verify invalidation
cache.invalidate(key)

assert cache.get(key) is None

print("PASS: Cache invalidated")


# Verify tenant-specific cache keys
other_key = incident_cache_key(
    uuid4(),
    incident_id
)

assert other_key != key

print("PASS: Tenant-specific cache keys")


# Verify rate limiting
rate_key = f"demo:{uuid4()}"

for _ in range(3):

    check_rate_limit(
        rate_key,
        limit=3,
        window_seconds=60
    )

try:

    check_rate_limit(
        rate_key,
        limit=3,
        window_seconds=60
    )

except HTTPException as exc:

    assert exc.status_code == 429

    print("PASS: Rate limit enforced")

else:

    raise AssertionError("Rate limit failed")


print("ALL REDIS CHECKS PASSED")