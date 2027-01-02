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
  a history of completed quiz sessions
- **LLM-judged quality pipeline** — a model independent of the question
  generator scores every item (administrative/wrong-answer/too-easy/poorly-
  written) and an auto-fixer repairs flagged questions, grounded in the
  same source material, before they're ever re-served

## Stack

| | |
|---|---|
| Backend | FastAPI (Python 3.12), SQLAlchemy async, raw-SQL migrations |
| Database | Postgres + pgvector (Supabase) |
| Session store | PostgreSQL on Fly (migration 013), Redis by default for local development |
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
