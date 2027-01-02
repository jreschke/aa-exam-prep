"""The active state and accepted answers must commit on the same PostgreSQL connection."""
from fastapi import Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db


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
    # Keep the dependency name for older imports. No second cache can replay deleted data.
    return PostgresSessions(db)
