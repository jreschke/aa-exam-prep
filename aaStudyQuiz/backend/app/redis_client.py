"""
App-level Redis client provider for FastAPI dependency injection. One client
is shared by all requests, so each request reuses a pooled connection instead
of paying for a new TLS handshake. from_url doesn't connect until first use.
"""
import redis.asyncio as redis

from app.config import settings


def _normalized_redis_url() -> str:
    url = settings.redis_url
    if url.startswith("redis://") and "upstash.io" in url:
        # Upstash's endpoint is TLS-only; see tests/conftest.py for the
        # same fix applied to the test fixture.
        url = url.replace("redis://", "rediss://", 1)
    return url


# health_check_interval: Upstash drops idle connections, so check before reusing an old one.
_client = redis.from_url(_normalized_redis_url(), decode_responses=True, health_check_interval=30)


async def get_redis():
    return _client
