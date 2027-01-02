"""
App-level Redis client provider for FastAPI dependency injection. One client
is shared by all requests, so each request reuses a pooled connection instead
of paying for a new TLS handshake. from_url doesn't connect until first use.
"""

import redis.asyncio as redis
from fastapi import Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import get_db


def _normalized_redis_url() -> str:
    url = settings.redis_url
    if url.startswith("redis://") and "upstash.io" in url:
        # Upstash's endpoint is TLS-only; see tests/conftest.py for the
        # same fix applied to the test fixture.
        url = url.replace("redis://", "rediss://", 1)
    return url


# health_check_interval: Upstash drops idle connections, so check before reusing an old one.
_client = redis.from_url(_normalized_redis_url(), decode_responses=True, health_check_interval=30)


class PostgresSessions:
    """Use the quiz request's existing DB session with the same expiry as Redis."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def get(self, key: str):
        return await self.db.scalar(
            text("""
            SELECT state FROM active_quiz_session
            WHERE session_key=:key AND expires_at > now() FOR UPDATE
        """),
            {"key": key},
        )

    async def set(self, key: str, value: str, *, ex: int):
        await self.db.execute(
            text("""
            INSERT INTO active_quiz_session(session_key, state, expires_at)
            VALUES (:key, :state, now() + make_interval(secs => :ttl))
            ON CONFLICT (session_key) DO UPDATE
            SET state=excluded.state, expires_at=excluded.expires_at
        """),
            {"key": key, "state": value, "ttl": float(ex)},
        )
        await self.db.execute(text("DELETE FROM active_quiz_session WHERE expires_at <= now()"))
        await self.db.commit()


async def get_redis(db: AsyncSession = Depends(get_db)):
    # Keep the existing dependency for local Redis deployments and test overrides.
    return PostgresSessions(db) if settings.quiz_session_store == "postgres" else _client
