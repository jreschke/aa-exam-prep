"""
Shared fixtures for tests that need a live Postgres (Supabase) or Redis
(Upstash) connection. Tests using these fixtures should be marked with
`pytestmark = pytest.mark.skipif("DATABASE_URL" not in os.environ, ...)`
(or REDIS_URL) so they skip cleanly in environments without live infra,
like this sandbox.
"""

import os

import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


@pytest_asyncio.fixture
async def db_session():
    database_url = os.environ["DATABASE_URL"]

    # Guard against the easy mistake: Supabase's dashboard gives you a plain
    # postgresql:// string, which SQLAlchemy resolves to the sync psycopg2
    # driver and fails with a confusing "asyncio extension requires an
    # async driver" error. Auto-correct it rather than fail cryptically.
    if database_url.startswith("postgresql://"):
        database_url = database_url.replace("postgresql://", "postgresql+asyncpg://", 1)
    elif not database_url.startswith("postgresql+asyncpg://"):
        raise ValueError(
            f"DATABASE_URL must use the postgresql+asyncpg:// scheme, got: "
            f"{database_url.split('://')[0]}://..."
        )

    engine = create_async_engine(
        database_url,
        # PgBouncer transaction-mode pooling (Supabase's recommended pooler,
        # used to work around the IPv6-only direct-connection hostname)
        # doesn't support asyncpg's prepared-statement cache. Disabling it
        # is safe on a direct connection too, just slightly less optimal.
        connect_args={"statement_cache_size": 0},
    )
    session_maker = async_sessionmaker(engine, expire_on_commit=False)
    async with session_maker() as session:
        yield session
        await session.rollback()  # never leave test data behind
    await engine.dispose()


@pytest_asyncio.fixture
async def redis_client():
    import redis.asyncio as redis

    redis_url = os.environ["REDIS_URL"]

    # Upstash's endpoint is TLS-only; a plain redis:// URL connects without
    # TLS and gets dropped by the server with an unhelpful "Connection
    # closed by server" error. Auto-correct rather than fail cryptically.
    if redis_url.startswith("redis://") and "upstash.io" in redis_url:
        redis_url = redis_url.replace("redis://", "rediss://", 1)

    client = redis.from_url(redis_url, decode_responses=True)
    yield client
    await client.aclose()


@pytest_asyncio.fixture
async def approve_revision(db_session):
    from app.models.orm import QuestionEvaluation

    async def approve(question):
        db_session.add(
            QuestionEvaluation(
                question_id=question.id,
                question_version=question.version,
                source="model",
                model_name="fixture",
                prompt_template_id="fixture",
                reasoning="Fixture pass",
                source_support="supported",
                passage_hash="fixture",
                decision="passed",
            )
        )
        await db_session.flush()
        question.review_state = "passed"
        await db_session.commit()

    return approve
