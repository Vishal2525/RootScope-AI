import os
from pathlib import Path
import json
import logging

import redis

from dotenv import load_dotenv
from redis.exceptions import RedisError


load_dotenv(Path(__file__).resolve().parent / ".env")

logger = logging.getLogger(__name__)


redis_client = redis.Redis.from_url(

    os.getenv(
        "ROOTSCOPE_REDIS_URL",
        "redis://127.0.0.1:6380/0"
    ),

    decode_responses=True,
    socket_connect_timeout=1,
    socket_timeout=1
)


class RedisCache:

    def __init__(self, client):

        self.client = client


    # Retrieve cached JSON
    def get(self, key):

        try:

            value = self.client.get(key)

            if value is None:
                return None

            data = json.loads(value)

            return data if isinstance(data, dict) else None

        except (RedisError, ValueError):

            logger.warning("Cache read failed")

            return None


    # Cache data with expiration
    def set(self, key, value, ttl=60):

        try:

            self.client.set(
                key,
                json.dumps(value),
                ex=ttl
            )

        except RedisError:

            logger.warning("Cache write failed")


    # Remove outdated data
    def invalidate(self, key):

        try:

            self.client.delete(key)

        except RedisError:

            logger.warning("Cache invalidation failed")


    # Cache-aside implementation
    def get_or_load(self, key, loader, ttl=60):

        cached = self.get(key)

        if cached is not None:
            return cached

        data = loader()

        if data is not None:
            self.set(key, data, ttl)

        return data


cache = RedisCache(redis_client)


# Generate a tenant-scoped incident key
def incident_cache_key(organization_id, incident_id):

    return (
        f"rootscope:incident:v1:"
        f"{organization_id}:{incident_id}"
    )

def get_cache():
    return cache
