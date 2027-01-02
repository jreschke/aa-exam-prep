# AA Exam Prep

AI-generated, source-cited multiple-choice quiz app for Anesthesia
Assistant certification exam prep. Every question is grounded in a real
source (lecture slides, study guides, PrimeKG), cited inline, and the app
adapts future quizzes to whatever sub-categories a user hasn't mastered
yet.

**Live app:** [jjreschke.com/anesthesia-assistant-study-tool](https://jjreschke.com/anesthesia-assistant-study-tool)

## Features

- **Category & comprehensive quizzes** — study one sub-category at a time,
  or take a weighted mix across all of them
- **Citations, always** — every answer shows the source it came from, no
  extra click; items not yet promoted to "confirmed" carry a visible
  "AI-generated — verify against source" warning
- **PrimeKG-supplemented grounding** — every question is still required to
  be grounded in a real ingested source chunk (slide/study guide), but
  generation also offers the model relevant PrimeKG facts (a local
  biomedical knowledge graph, FTS5-searched) as optional context; if the
  model actually draws on one, its node id is recorded on the citation
- **Mastery tracking** — two consecutive perfect passes through a
  sub-category marks it mastered; mastered categories are sampled less
  often (configurable: reduced rate or excluded) so study time goes where
  it's needed
- **Disputes** — flag a question as wrong with your own source; resolved
  disputes are logged as versioned pipeline changes so the same error
  doesn't repeat
- **Stats & recent activity** — per-category accuracy, mastery status, and
  full answer history for new quizzes, including incomplete sessions
- **Versioned source review** checks each new or revised question against its cited
  passage. Existing questions remain available with warnings during the gradual audit.
  Open disputes, held decisions and exclusions block quiz access.

## Question review rollout

Apply backend migration 014 in one transaction before deploying the API. It
snapshots existing versions and preserves earlier exclusions. Use the admin
review table to track current versions by topic. An automated pass preserves
the AI warning and cannot establish that the source itself is accurate.

From `aaStudyQuiz/backend`, preview with `python -m scripts.run_judge --limit 5`.
Apply migration 015 and deploy answer history before running live batches.
Check permission to send each question and cited passage to the selected provider.
Set `REVIEW_MODEL` to a model distinct from the generator and fixer. Keep keys
in the worker environment or its private, ignored `.env` file.

- For OpenRouter, set `REVIEW_PROVIDER=openrouter`, `OPENROUTER_API_KEY`
  and a model ID such as `openai/gpt-4.1-mini`. The worker requires structured
  output and zero data retention. It stops if the provider cannot comply.
- For direct Anthropic review, set `REVIEW_PROVIDER=anthropic` and
  `ANTHROPIC_API_KEY`.

Both apply commands incur model costs.

1. Run `python -m scripts.run_judge --limit 5 --apply` for one batch. Each
   decision commits separately. The batch stops after three holds or a model
   failure. Check the counts before resuming. Stop launching batches to pause.
2. Run `python -m scripts.run_fix --limit 5 --apply` to attempt eligible repairs.
   Each held revision has two attempts. Administrative, independently excluded
   and already repaired items stay out of automatic repair.
3. Repeat the judge batch to check revised versions. A missing or ambiguous
   source requires a source correction. A new version cannot reuse an old pass.

## Question Review Center

Apply migration 016 before deploying. Admins can inspect individual versions,
compare evidence with approved passages, see aggregate score adjustments and
queue single-question jobs. Moving a question to a different topic creates a
pending revision. Verification is a separate explicit action. Older reviews
may have no saved excerpt.

Run `python -m scripts.review_queue --watch` from the backend on a trusted
Mac with the private database and model credentials. Omit `--watch` to handle
at most one queued job. Stop with Ctrl+C. This worker never samples the wider
bank. OpenRouter corrections use GPT-5 mini followed by an independent review.
A failed or stale job cannot approve a question. Interrupted jobs are marked
failed after 15 minutes when the worker next checks in. Requeue explicitly.

## Answer history

Apply migration 015 atomically before upgrading the API. PostgreSQL now stores
active state, every accepted answer and mastery in one transaction. Redis is
unnecessary for quiz requests. Sessions created before the upgrade require
a fresh start. Older summary-only scores and mastery form the baseline.

Stats shows the original choice and answer key in display order. Validated
disputes and automatic findings of incorrect, contradictory or administrative
content remove the affected revision from scoring. A wording edit, quality
hold or pending dispute leaves past scores alone. Replay resets a streak on
any valid miss. Only a nonempty perfect category pass advances it. Export and
reset cover partial quizzes too. Reset removes temporary recovery state.

## Stack

| | |
|---|---|
| Backend | FastAPI (Python 3.12), SQLAlchemy async, raw-SQL migrations |
| Database | Postgres + pgvector (Supabase) |
| Session store | PostgreSQL for active state and durable answers (migrations 013–015) |
| Auth | Supabase Auth (JWT) |
| Generation / embeddings | Llama 3.1 8B + MedEmbed-large-v0.1, self-hosted via local Ollama (NVIDIA's `integrate.api.nvidia.com` is a supported swap-in backend, same interface) |
| Knowledge graph | PrimeKG, local SQLite + FTS5 — supplementary fact grounding offered to the generator alongside the required source chunk |
| Judge / auto-fixer | Claude Sonnet 5 (Anthropic SDK) |
| Frontend | Next.js (Pages Router), TypeScript |
| Hosting | Fly.io (backend), Vercel (frontend) |

## Repo layout

- `aaStudyQuiz/backend/` — FastAPI app (`app/`), raw SQL migrations (`migrations/`),
  one-off scripts (`scripts/`), tests (`tests/`)
- `aaStudyQuiz/frontend/` — Next.js app (`src/`)
- `.github/workflows/ci-cd.yml` — tests on every PR/push
  to `main`; deploys `aaStudyQuiz/backend/` to Fly.io and relies on Vercel's GitHub
  integration for the frontend

## Getting started

See [`quickstart.md`](aaStudyQuiz/quickstart.md) for full setup (env vars, migrations,
seeding, running both apps locally) and a golden-path walkthrough of the
whole feature set.

```bash
# backend
cd aaStudyQuiz/backend && pip install -e . && cp .env.example .env
uvicorn app.main:app --reload

# frontend
cd aaStudyQuiz/frontend && npm install && cp .env.example .env.local
npm run dev
```

## Testing

```bash
cd aaStudyQuiz/backend && pytest       # contract/unit always run; DB/Redis-backed tests skip cleanly without live infra
cd aaStudyQuiz/frontend && npx vitest run
```

## Docs

- [`quickstart.md`](aaStudyQuiz/quickstart.md) — setup, run, golden-path check, deploy
- [`spec.md`](aaStudyQuiz/spec.md) — feature spec
- [`plan.md`](aaStudyQuiz/plan.md) — implementation plan
- [`tasks.md`](aaStudyQuiz/tasks.md) — task breakdown and live test status
- [`constitution.md`](aaStudyQuiz/constitution.md) — the nine project principles
  (source-grounded content only, traceable citations, warned-release +
  user-sourced correction, exam-aligned taxonomy, defensible MCQ design,
  flexible assessment modes, licensing & data integrity, iterative QA,
  adaptive memory & mastery tracking) that every pipeline decision in this
  repo is checked against

## Presentation references

See [Presentation setup](aaStudyQuiz/PRESENTATIONS.md) for citation matching, optional local PDFs and approved viewer access.
