# Quickstart

Fresh-environment setup and sanity-check steps for the AA Exam Prep MCQ
quiz feature. Run this end-to-end (T067) before considering the feature
done, and again after any change that touches setup/deploy.

## 1. Prerequisites

- Python 3.12, Node 20+
- A Supabase project (Postgres + pgvector + Auth) and an Upstash Redis
  instance - see `plan.md`'s Deployment section for why these two
- Local Ollama running llama3.1:8b (generation) and MedEmbed-large-v0.1
  (embeddings) - see `backend/docker-compose.llm.yml`; this is what
  actually produced the real question corpus. An NVIDIA
  `integrate.api.nvidia.com` API key is a supported cloud alternative
  (same interface) but wasn't used for the real data. Only needed for the
  generation steps either way

## 2. Backend

```bash
cd backend
pip install -e .
cp .env.example .env   # fill in DATABASE_URL, SUPABASE_URL, SUPABASE_JWT_SECRET, REDIS_URL, NVIDIA_API_KEY
```

Apply migrations 001-011 in order to your Supabase Postgres instance, skipping
008 (superseded, see tasks.md). `PSQL_URL` is your plain `postgresql://`
connection string, without the `+asyncpg` that `DATABASE_URL` has:

```bash
for f in migrations/0*.sql; do
  case "$f" in *008_*) continue ;; esac
  psql "$PSQL_URL" -v ON_ERROR_STOP=1 -f "$f"
done
```

Seed the taxonomy (idempotent, safe to re-run):

```bash
python -m scripts.seed_taxonomy
```

Run the test suite - contract/unit tests always run; DB/Redis-backed
tests run for real when `DATABASE_URL`/`REDIS_URL` are set, and skip
cleanly otherwise. Those come from `.env.test`, never `.env` (see
`pyproject.toml`'s `env_files` setting) - this is deliberate, so a test
run can never write real rows into the live Supabase/Upstash instances
`.env` points at. First-time setup:

```bash
docker compose -f docker-compose.test.yml up -d   # local Postgres+pgvector and Redis
cp .env.test.example .env.test
pytest -q
```

Start the API:

```bash
uvicorn app.main:app --reload
```

`GET http://localhost:8000/health` should return `{"status": "ok"}`.

## 3. Frontend

```bash
cd frontend
npm install
cp .env.example .env.local   # fill in NEXT_PUBLIC_SUPABASE_URL, NEXT_PUBLIC_SUPABASE_ANON_KEY, NEXT_PUBLIC_API_URL
npx tsc --noEmit
npx vitest run
npm run dev
```

Visit `http://localhost:3000` - you should land on `/` and be redirected
to `/auth/login` (no session yet, per `RequireAuth`).

## 4. Golden-path sanity check

1. Sign up a user at `/auth/signup` (or log in if you already have one).
2. Add your Supabase user id to `ADMIN_USER_IDS` and restart the API. As
   that admin, `POST /resources` to create a `SourceResource`, `PATCH` its
   `license_status` to `cleared`, then `POST /resources/{id}/activate`.
3. Upload content with `POST /resources/{id}/ingest-pdf`, then run the batch
   generation job for a sub-category:
   `python -m scripts.generate_batch --category-id <uuid> --category-name "Pharmacology" --count 20`
   - this persists real `warned` questions.
4. In the browser: `/categories` → select a sub-category with generated
   questions → answer a few → note the `⚠ AI-generated` badge and that
   the citation shows alongside the answer with no extra click (NFR-001).
5. Dispute one item from the answer screen, filling in both required
   fields.
6. As an admin, resolve the dispute:
   `POST /disputes/{id}/resolve` with `outcome=validated`, a
   `changed_component`, and a `description` - then `GET /disputes/{id}`
   and confirm the full audit trail (who/what/what-changed) reads back
   (NFR-002).
7. Visit `/stats` - confirm the mastery table renders, the retention
   toggle works, and Export/Reset both function (NFR-003).

## 5. Deploy

See `plan.md`'s Deployment & Hosting section - Vercel (frontend) and
Fly.io (backend) auto-deploy on merge to `main` via the GitHub Actions
workflow in `.github/workflows/`.
