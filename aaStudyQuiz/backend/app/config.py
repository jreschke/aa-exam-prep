"""
Environment-driven settings. All secrets (DB URL, Redis URL, Anthropic key,
Supabase JWT secret) are read from environment variables only â€” never
hardcoded, per plan.md's Secrets Management section. Populate a local
`.env` from `.env.example` for development; in deployment these are set as
Fly.io / Vercel secrets.
"""
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # extra="ignore": a setting removed from this class must not crash anyone's older .env.
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Supabase Postgres (includes pgvector extension) - see plan.md Deployment section
    database_url: str = "postgresql+asyncpg://user:password@localhost:5432/aa_exam_prep"

    # Upstash Redis - short-term (session) memory store, per FR-019
    quiz_session_store: Literal["redis", "postgres"] = "redis"
    redis_url: str = "redis://localhost:6379/0"

    # Chat model for question generation, via any OpenAI-compatible API: NVIDIA's integrate
    # API by default, or local Ollama by changing these (what produced the real corpus).
    nvidia_api_key: str = ""
    nvidia_base_url: str = "https://integrate.api.nvidia.com/v1"
    kimi_model: str = "moonshotai/kimi-k2.6"

    # Embedding model, through the same API settings as above. Must output 1024-dim
    # vectors to match the `vector(1024)` column in migrations/007_resource_chunk.sql, and
    # must be the same model that embedded the stored chunks: a different model with the
    # same dimensions gives no error, only meaningless search results.
    nvidia_embedding_model: str = "nvidia/nv-embedqa-e5-v5"

    # Local SQLite store for PrimeKG (drug/disease/phenotype/anatomy facts).
    # Deliberately NOT in Supabase Postgres: PrimeKG is read-only reference
    # data (load once, query many times), doesn't need pgvector (lookup is
    # keyword/FTS, not embedding similarity), and its size - even filtered -
    # would eat into Supabase's 500MB free-tier cap for no benefit. SQLite's
    # only real limitation (no concurrent writers) doesn't matter for
    # read-only reference data. This only works for local dev / single-
    # instance deployments - a horizontally-scaled Fly.io deployment would
    # need this file on a shared persistent volume, not per-machine.
    primekg_sqlite_path: str = "./primekg.db"

    # Supabase Auth - JWT verification, per FR-020
    supabase_jwt_secret: str = ""
    supabase_url: str = ""

    presentation_dir: str = ""
    presentation_bucket: str = ""
    supabase_service_role_key: str = ""
    # Comma-separated Supabase user ids allowed to use admin routes (app.auth.require_admin).
    admin_user_ids: str = ""

    # Claude Sonnet 5 via the official Anthropic SDK - LLM-judge question
    # scoring only (app/evaluation/judge.py), kept independent of whichever
    # model generates questions (NVIDIA/Ollama, via kimi_model above) so a
    # generator can't rate its own output favorably.
    anthropic_api_key: str = ""

    # All-of/none-of-the-above cap, per FR-011 (Constitution V)
    all_none_of_above_max_share: float = 0.05

    # Mastery retention sampling default, per FR-015
    mastered_retention_sample_rate: float = 0.25

    # Frontend origin(s) allowed to call this API cross-origin (Next.js on
    # Vercel in prod, localhost in dev). Comma-separated.
    frontend_origins: str = "http://localhost:3000"


settings = Settings()
