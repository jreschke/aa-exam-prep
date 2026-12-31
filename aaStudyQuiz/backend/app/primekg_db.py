"""
Async session provider for the local PrimeKG SQLite store - separate
engine from app/db.py's Postgres one, since PrimeKG deliberately lives
outside Supabase (see app/config.py's primekg_sqlite_path docstring).
"""
from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings

_primekg_engine = create_async_engine(f"sqlite+aiosqlite:///{settings.primekg_sqlite_path}")
_primekg_session_maker = async_sessionmaker(_primekg_engine, expire_on_commit=False)


async def get_primekg_db() -> AsyncGenerator[AsyncSession, None]:
    async with _primekg_session_maker() as session:
        yield session
