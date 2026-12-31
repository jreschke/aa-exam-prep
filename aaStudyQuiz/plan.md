# Implementation Plan: AI-Generated, Source-Cited MCQ Quiz Experience

**Branch**: `001-mcq-quiz-experience` | **Date**: 2026-07-21 | **Spec**: `spec.md`
**Constitution**: v2.1.0
**Input**: Feature specification at `spec.md` (all clarifications resolved)

**Status note**: This is the active plan for the current build cycle. An
AWS Bedrock AgentCore alternative exists at `plan-bedrock-agentcore.md` and
is deliberately deferred to a future version — not pursued now.

## Summary
Build a system that ingests approved study resources (lecture slides, study
guides, PrimeKG), generates source-cited MCQs from them via an LLM pipeline,
and serves them through category or comprehensive quiz modes. Every item
ships `warned` by default with a visible disclaimer; users can dispute an
item with their own evidence, which — once validated — corrects the
generation pipeline going forward. Quiz sampling adapts per user via
long-term, per-sub-category mastery tracking, layered on an even-by-default
comprehensive distribution, with short-term session state scoped to a single
app run.

## Technical Context

| Aspect | Decision | Notes |
|---|---|---|
| Language/Runtime | Python 3.12 (backend), TypeScript (frontend) | Assumption — not specified by user; revisit if a different stack is preferred |
| Backend framework | FastAPI | Async-friendly for LLM calls, good typing/validation via Pydantic for structured citations/disputes |
| Frontend framework | React + Next.js | Assumption — target platform below drives this; swap if native/mobile is actually wanted |
| LLM provider | Kimi K2.6, hosted via NVIDIA's OpenAI-compatible integrate API (per Constitution's model/version logging requirement) | Used for both generation and dispute-triage assistance |
| Primary storage | PostgreSQL | Questions, taxonomy, disputes, mastery records, resource metadata |
| Vector/semantic retrieval | pgvector extension on Postgres | Chunk-level retrieval over slide/guide text for grounding generation |
| Knowledge graph (PrimeKG) | Loaded as a queryable graph store (Neo4j) OR flattened into Postgres node/edge tables | **[NEEDS CLARIFICATION: PrimeKG is large; whether full graph-traversal queries are needed or simple fact-lookup suffices determines this — defaulting to flattened Postgres tables for MVP, revisit if multi-hop graph queries prove necessary]** |
| Short-term (session) memory | In-memory on client during the app run + ephemeral server-side record (e.g., Redis) keyed to a session token, discarded on app exit | Matches FR-019: no persistence across relaunch; no client storage APIs used per Artifact/product constraints where applicable |
| Long-term (user) memory | Postgres, per-user per-sub-category mastery table | Durable; user-exportable/deletable per NFR-003 |
| Auth | Supabase Auth (or Clerk/Auth.js) | Assumption — satisfies FR-020's minimal identity dependency; Supabase Auth is the default pick since Supabase is also the Postgres host (see Deployment section) |
| Target platform | Web application (responsive, desktop + mobile browser) | Assumption — "exits the app/program" in FR-019 is treated as closing the browser tab/app instance |
| Testing | pytest (backend), Vitest + React Testing Library (frontend) | Contract tests for citation resolution and dispute flow are priority |
| Performance goals | Citation display alongside answer with no separate lookup step (NFR-001); generation pipeline runs offline/batch, not on the user's critical path | Real-time constraint only applies to already-generated, published content |
| Constraints | No PHI ingestion; per-resource license tracking gates ingestion; every generated item logs model/version/prompt template | Constitution VII, Content Pipeline Constraints |
| Scale/scope | Single-tenant initial deployment; per-user data isolated; question bank size bounded by ingested resource volume | Assumption — revisit if multi-tenant/institutional deployment is a goal |

## Constitution Check

| Principle | Plan compliance |
|---|---|
| I. Source-Grounded Content Only | Generation pipeline requires a resolved retrieval hit (Postgres/pgvector chunk or PrimeKG fact) before an item is created; ungrounded candidates are dropped pre-storage, not merely flagged. |
| II. Traceable Citations | `Question.citation` is a required, non-null structured field (source id, locator, optional PrimeKG node/edge ids) enforced at the DB schema level. |
| III. Warned Release & Correction | `Question.status` enum (`warned`/`confirmed`); `Dispute` entity requires both `claimed_error` and `user_source` fields — API rejects incomplete submissions (FR-004/FR-005). |
| IV. Exam-Aligned Taxonomy | `TaxonomyCategory` versioned table; `Question` has a required FK to at least one sub-category; no ad hoc string tags. |
| V. Defensible MCQ Design | Generation prompt template encodes item-writing rules; a post-generation validator rejects items violating single-best-answer, distractor-homogeneity, or the 5% all/none-of-the-above cap (FR-011) before storage. |
| VI. Flexible Assessment Modes | Quiz-session service exposes `mode: category | comprehensive`; comprehensive sampler defaults to even distribution per sub-category (FR-009), layered with mastery weighting. |
| VII. Licensing & Data Integrity | `SourceResource.license_status` gates ingestion; ingestion job refuses to index a resource without a cleared status; no PHI fields anywhere in schema. |
| VIII. Iterative QA | Every pipeline change resulting from a resolved dispute is written as a `PipelineChange` record referencing the `Dispute` id — not a silent in-place edit. |
| IX. Adaptive Memory & Mastery | `MasteryRecord` (per user, per sub-category) tracks consecutive full-pass correctness (FR-014); sampler reads it to weight selection and apply the quarter-rate/opt-out retention setting (FR-015/FR-015a). |

**Gate result**: PASS. No principle requires a documented exception at this
stage. One open technical unknown (PrimeKG storage approach) is deferred to
Phase 0 research below and does not block starting design.

## Project Structure

```
backend/
├── app/
│   ├── ingestion/          # resource intake, license gating, chunking/embedding
│   ├── generation/         # LLM prompt templates, item-writing validator, PrimeKG lookup
│   ├── taxonomy/           # category CRUD, versioning
│   ├── quiz/                # session service (short-term), sampler (even + mastery-weighted)
│   ├── disputes/           # dispute intake, resolution, pipeline-change logging
│   ├── mastery/             # long-term stats read/write, mastery threshold evaluation
│   └── models/              # Pydantic schemas + ORM models for all Key Entities
├── tests/
│   ├── contract/            # citation-required, dispute-required-fields, cap enforcement
│   ├── integration/          # end-to-end quiz session flows
│   └── unit/
└── migrations/

frontend/
├── src/
│   ├── pages/                # category select, comprehensive quiz, quiz-taking, dispute form, stats view
│   ├── components/
│   └── lib/                  # session-token handling (in-memory only)
└── tests/
```

**Structure decision**: Web application split (backend API + frontend SPA),
matching the "Target platform" decision above.

## Deployment & Hosting

Chosen for this build cycle to minimize infra to operate at MVP scale; the
AWS Bedrock AgentCore alternative (`plan-bedrock-agentcore.md`) is deferred
to a future version, not built now.

| Component | Host | Notes |
|---|---|---|
| Frontend (Next.js) | **Vercel** | Deploys from GitHub; handles SSL/CDN automatically |
| Backend (FastAPI) | **Fly.io** | Dockerfile-based deploy; scale-to-zero supported for cost control at low traffic |
| Database (Postgres + pgvector) | **Supabase** | Managed Postgres with pgvector pre-supported; also hosts auth (see below) so identity and data live in one place |
| Short-term session store | **Upstash Redis** | Serverless/pay-per-request billing fits the "session ends on app exit" model without managing TTL infra by hand |
| Auth (FR-020) | **Supabase Auth** | Sign-up/login/session-to-`user_id` mapping; full auth UX (password reset, SSO) out of scope for this feature, per spec |
| LLM calls | Kimi K2.6 via NVIDIA's integrate API, called directly from the FastAPI backend | API key stored as a Fly.io secret, never committed to the repo |
| Domain | Custom domain → Vercel (frontend); API subdomain → Fly.io | |

**CI/CD**: GitHub Actions workflow runs `pytest` (backend) and `vitest`
(frontend) on every PR; merges to `main` auto-deploy frontend (Vercel) and
backend (Fly.io) on green build.

**Secrets management**: NVIDIA API key, Supabase connection string/anon
key, Upstash Redis URL all stored in each platform's secret store (Vercel
env vars, Fly.io secrets) — never in `.env` files committed to the repo.

**Future path**: if traffic/cost pressure outgrows this setup, the natural
next step is containerizing everything onto AWS ECS Fargate or Cloud Run
with a managed Postgres (RDS/Cloud SQL) — or adopting the AgentCore stack in
`plan-bedrock-agentcore.md` wholesale, which already has this scaling story
built into its managed-services design. Neither is in scope now.

## Phase 0: Research

Unknowns to resolve before/alongside detailed design:
1. **PrimeKG storage/query approach** — benchmark whether flattened
   Postgres tables satisfy the fact-lookup patterns needed for citation and
   generation, or whether true multi-hop graph queries (favoring Neo4j) are
   required. *(Blocks: `generation` module's PrimeKG lookup interface.)*
2. **Exam-blueprint weighting source** — per spec FR-009, this is now
   optional (not default), but still needs a data source if/when offered;
   research what's publicly available for the AA certification blueprint.
3. **License metadata format** per ingested resource — confirm what
   license/usage terms are actually attached to the user's lecture slides
   and study guides so `SourceResource.license_status` gating is meaningful
   rather than a rubber stamp.
4. **LLM cost/latency profile** for batch generation at expected resource
   volume, to size the offline generation job.
5. **Auth provider finalization** — confirm Supabase Auth covers the
   sign-up/login/session-mapping needs of FR-020, or whether a dedicated
   provider (Clerk/Auth.js) is preferable given the rest of the Supabase-
   centered hosting choice.

Output: `research.md` capturing decisions and rationale for each item above.

## Phase 1: Design & Contracts

- **Data model** (`data-model.md`): formalize the Key Entities from
  `spec.md` — `Question`, `SourceResource`, `TaxonomyCategory`, `Dispute`,
  `QuizSession` (short-term), `MasteryRecord` (long-term), plus the new
  `PipelineChange` entity implied by Constitution VIII/FR-006.
- **API contracts** (`contracts/`): REST endpoints for
  `POST /quiz/sessions` (start category/comprehensive quiz),
  `POST /quiz/sessions/{id}/answers`, `POST /disputes`,
  `GET /users/{id}/mastery`, `DELETE /users/{id}/mastery` (per NFR-003), and
  ingestion/admin endpoints for resource intake and license status.
- **Contract tests**: one failing test per endpoint asserting the
  constitution-derived invariants (e.g., a `Question` response never lacks a
  citation; a `Dispute` POST without `user_source` returns 422).
- **Quickstart** (`quickstart.md`): local dev setup — Postgres + pgvector,
  seed taxonomy, seed a small ingested-resource sample, run generation job,
  take a sample quiz end-to-end.

## Phase 2: Task Generation Approach
*(Description only — actual tasks are produced by `/tasks`, not this plan.)*
Tasks will be derived from Phase 1 contracts and data model in this order:
ingestion + licensing gate → generation + validator (incl. citation
enforcement and 5% cap) → taxonomy → quiz session/sampler (even default +
mastery weighting) → dispute flow + pipeline-change logging → mastery
read/write + retention setting → frontend flows. Each contract test becomes
its own task before the implementation task that makes it pass, per
standard TDD ordering.

## Complexity Tracking
No constitution deviations requiring justification at this stage.

## Progress Tracking
- [x] Phase 0 scope defined (research questions listed above)
- [x] Phase 1 scope defined (entities/contracts listed above)
- [ ] Phase 0 research executed → `research.md`
- [ ] Phase 1 design executed → `data-model.md`, `contracts/`, `quickstart.md`
- [ ] Constitution re-check post-design
- [ ] Ready for `/tasks`

**Gate status**: Initial Constitution Check — PASS. Post-Design Constitution
Check — pending Phase 1 completion.
