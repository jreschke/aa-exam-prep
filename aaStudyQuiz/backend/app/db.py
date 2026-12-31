"""
App-level async database engine/session provider, used by FastAPI routes
via dependency injection. Applies the same defensive scheme-normalization
and PgBouncer-pooler compatibility as tests/conftest.py, since production
runs against the same Supabase pooler.
"""
from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings


def _normalized_database_url() -> str:
    url = settings.database_url
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
    return url


_engine = create_async_engine(
    _normalized_database_url(),
    connect_args={"statement_cache_size": 0},  # PgBouncer transaction-mode compatibility
)
_session_maker = async_sessionmaker(_engine, expire_on_commit=False)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with _session_maker() as session:
        yield session
