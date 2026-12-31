# Tasks: AI-Generated, Source-Cited MCQ Quiz Experience

**Input**: `spec.md`, `plan.md` (active plan — FastAPI/Next.js/Supabase/Fly.io/Upstash stack)
**Constitution**: v2.1.0
**Prerequisite**: Phase 0/1 artifacts (`research.md`, `data-model.md`, `contracts/`, `quickstart.md`) should exist or be produced alongside these tasks — several tasks below assume the contracts they test are already sketched.

## Conventions

**Live status (as of last full run against real Supabase/Upstash)**: 117
passed, 0 skipped (backend); `frontend`: `npx tsc --noEmit` clean, `npx
next build` clean (9/9 pages), `npx vitest run` 3/3 passing (T064).

**Phase 3.11 (Integration & Polish) complete**:
- **T061/T062** are real integration tests against live Postgres/Redis
  (`tests/integration/test_full_flow.py`,
  `test_mastery_progression.py`), not repository-unit-tests-in-disguise -
  they chain ingestion → generation-output-persistence → quiz-session →
  dispute → resolution, and separately drive `record_pass_result` through
  two consecutive perfect passes to confirm mastery flips and that
  `compute_sample_distribution` actually reweights as a result. The
  "generate" step persists a `QuestionCandidate` directly rather than
  calling the real LLM - see the test file's docstring for why (already
  covered elsewhere, would just make this test slow/flaky/costly).
- **T063** added `app/generation/validator.flag_negative_stem` - a
  heuristic negative-stem detector that didn't exist anywhere in code
  before (T031's prompt instruction had no validator-side backstop, unlike
  the all/none-of-the-above cap's dual prompt+validator enforcement). It
  flags only; never raises, since a negative stem isn't invalid, just
  worth a reviewer's second look. Also added cap-boundary edge cases
  (empty batch, 100%-vs-100%-cap, custom stricter caps).
- **T064** needed two `vitest.config.ts` fixes that had nothing to do
  with the test itself: no `@/*` path alias (added `resolve.alias`) and
  no JSX runtime configured for `.tsx` test files (added `esbuild.jsx:
  "automatic"`) - without both, every future frontend test file would
  have hit the same wall.
- **T065**: no dedicated load-testing infra exists for this project, so
  this is a structural-guarantee test + smoke latency reading, not a real
  load test - see `test_answer_latency.py`'s docstring.
- **T066** surfaced a real gap: NFR-002 ("dispute audit trail MUST be
  auditable after the fact") had no read path at all - `Dispute`/
  `PipelineChange` were fully recorded but nothing could fetch them back.
  Added `GET /disputes/{id}` (`disputes/routes.py`) returning the dispute
  plus its linked `PipelineChange`, then verified NFR-002 and NFR-003
  end-to-end in `test_audit_and_export.py`.
- **T067**: wrote `quickstart.md` (referenced by this file's header since
  the start but never created) and ran its automatable steps for real:
  full `pytest` suite, `npx tsc --noEmit`, `npx vitest run`, booted the
  FastAPI server and hit `/health`, booted the Next.js dev server in a
  real browser and confirmed `RequireAuth` correctly redirects `/` and
  `/categories` to `/auth/login` when logged out, and that a login attempt
  fails cleanly (no crash, no console error) with a placeholder Supabase
  anon key. **Not run**: the fully-authenticated golden path (sign up →
  generate → take quiz → dispute → resolve → stats), since that needs a
  real `NEXT_PUBLIC_SUPABASE_ANON_KEY` (only `SUPABASE_JWT_SECRET`/
  `SUPABASE_URL` were available, not the anon key) and a real NVIDIA API
  key for generation - a human with those credentials should walk
  `quickstart.md` section 4 once before calling this feature fully done.

**Phase 3.10 (Frontend) complete, previously fully unscaffolded**: the
frontend was just `package.json`/`tsconfig.json`/`vitest.config.ts` with
no `src/` at all - this phase added the whole Next.js Pages Router app on
top of that: `next.config.js`, `src/lib/{supabaseClient,useAuth,session,
apiClient}.ts`, `src/components/{RequireAuth,DisputeForm}.tsx`, and all
seven pages (`auth/login`, `auth/signup`, `categories`, `comprehensive`,
`quiz/[sessionId]`, `stats`, plus an `index` hub). Two decisions worth
flagging:
- `session.ts` (T059) is a plain module-level singleton (`useSyncExternalStore`
  under the hood), not React context - deliberately so a page refresh loses
  it, matching FR-019 ("session ends on app exit") given there's still no
  `GET /quiz/sessions/{id}` HTTP resume endpoint (T023's contract test only
  exercises `session_store.py` directly, not a route - see Phase 3.7). The
  quiz-taking page detects a stale/missing session on mount and sends the
  user back to `/categories` rather than erroring.
- `stats.tsx`'s retention toggle needed a backend endpoint that didn't
  exist yet: `app/mastery/repository.set_retention_preference` (from T051)
  had no route wired to it. Added `PATCH /users/{id}/mastery/{sub_category_id}/retention`
  in `app/mastery/routes.py` to close that gap - a small, in-scope backend
  addition, not scope creep, since T058 explicitly requires this toggle to
  work end-to-end. Also added `CORSMiddleware` to `backend/app/main.py`
  (new `FRONTEND_ORIGINS` setting) since none existed and the browser
  frontend can't call a different-origin API without it.

**T052 complete**: comprehensive-mode `POST /quiz/sessions` now fetches
the user's real `MasteryRecord` rows (`mastery.repository.list_for_user`)
and passes them into `compute_sample_distribution` instead of `{}`.
Category-mode sessions now produce mastery data too: session state
(`session_store.py`) gained `question_categories` (question id ->
sub-category id, built from the full pool fetched at session creation)
and `mastery_processed_categories`; each answer is now recorded with
`is_correct`, and `sampler_category.py` gained two pure helpers -
`full_pass_complete_for_category` and `pass_was_perfect_for_category` -
that `quiz/routes.py`'s `submit_answer` uses to detect when a session has
just served every question in one of its sub-categories, at which point
it calls `mastery.repository.record_pass_result` once (guarded by
`mastery_processed_categories` so a category is never double-counted in
one session) and the T050 evaluator updates `mastery_status` for future
sessions. Comprehensive mode deliberately never triggers this - it only
samples a subset of each category's pool, so "a full pass" isn't a
coherent event there (see `quiz/routes.py`'s module docstring). New unit
coverage in `tests/unit/test_sampler_category.py`.

**T049/T053 done, T052 still partial**: `app/mastery/repository.py`
(T049) adds CRUD + `record_pass_result` (wraps T050's pure
`evaluate_pass` with the actual attempts/correct_count/last_attempt_at
bookkeeping) on top of the `MasteryRecord` ORM model that already existed
in `app/models/orm.py`. `GET/DELETE /users/{id}/mastery` (T053, in
`app/mastery/routes.py`) are self-only (403 if the path `user_id` doesn't
match the JWT subject) and wired into `main.py`. **`T052` is still only
half-wired**: `sampler_comprehensive.py` already accepted a
`mastery_by_category` param before this session, but nothing yet calls
`record_pass_result` when a quiz pass completes, and `quiz/routes.py`
still passes `mastery_by_category={}` (see its own docstring) - so live
mastery data is trackable and queryable via the new repository/endpoints,
but doesn't yet feed back into sampling. Wiring that requires the quiz
session flow (`quiz/routes.py` / `session_store.py`) to detect "pass
complete" and call `record_pass_result`, then have `start_session` fetch
real records instead of `{}` - left for a follow-up rather than rushed
here.

**Phase 3.8 (Dispute & Pipeline-Change Logging) complete**: `POST
/disputes` (T045) creates a `Dispute` row and immediately reverts the
disputed `Question` to `warned` status per FR-005 (T048, done inside
`disputes/repository.create_dispute` rather than as a separate step - a
dispute and its status-revert are one atomic write, not two). Submission
also runs a best-effort `attempt_auto_check` (T046) against the question's
own taxonomy category via the existing retrieval interface (T029) and
surfaces any matching passage as a `lead_locator` for the human
reviewer - it never auto-confirms or auto-rejects a claim, since FR-006
reserves that judgment for a human. `POST /disputes/{id}/resolve` is the
reviewer action: `outcome='validated'` calls `apply_pipeline_correction`
(T047), which writes a `PipelineChange` row and links it back via
`Dispute.pipeline_change_id`; `outcome='rejected'` records
`resolution_notes` with no pipeline change. Dispute/pipeline-change status
values match the DB CHECK constraints in `migrations/004_dispute.sql` and
`005_pipeline_change.sql` (`open`/`resolved_valid`/`resolved_rejected` and
a fixed `changed_component` enum) - the route's `DisputeResolve` schema
mirrors those constraints as `Literal` types so a bad value 422s instead
of failing as an opaque DB error.

**Phase 3.7 (Quiz Session & Sampler) complete**: `POST /quiz/sessions`
(category or comprehensive mode) and `POST /quiz/sessions/{id}/answers`
are live. Both modes share the same underlying `pass_order` +
`next_unserved_question` mechanism (T040) - comprehensive mode just builds
its pass_order differently at session-creation time (proportional sampling
across sub-categories via T041's distribution + a new
`select_comprehensive_pool` helper with shortfall backfill), then both
modes are served identically afterward. **Mastery weighting (T052) is
intentionally not wired into the comprehensive endpoint yet** -
`mastery_by_category={}` is passed, which `compute_sample_distribution`
correctly treats as even distribution (the honest default until T049's
`MasteryRecord` repository exists) rather than a stub that needs revisiting
later - wiring in real mastery data will be a one-line change once T049-51
land.

**Phase 3.6 (Taxonomy) complete**: seed data is sourced from NCCAA's real,
official Certification Exam Content Outline (Rev. 2021) - 6 major content
areas with their actual published weights (Principles of Anesthesia 9%,
Physiology/Pathophysiology/Management 19%, Instrumentation/Monitoring/
Delivery Systems 15%, Subspecialty Care 31%, Pharmacology 18%, Regional
Anesthesia & Pain Management 8% - sums to exactly 100%, verified by test),
each with real sub-categories pulled from the handbook, not invented. Run
`python -m scripts.seed_taxonomy` against your live DB to populate it
(idempotent - safe to re-run). Source:
https://nccaa.org/CertificationExamHandbook.pdf (pp. 13-35) - NCCAA revises
this periodically (last JA 2021, next expected 2027-2029), so re-verify
against the current handbook before treating this seed data as current for
an active study cycle.

**PrimeKG moved to local SQLite**, not Supabase Postgres. It's read-only
reference data that doesn't need pgvector (lookup is FTS5 keyword search,
not embedding similarity), and even filtered to clinically-relevant node
types, loading it into Supabase risked the 500MB free-tier database cap
for no real benefit. New/changed:
- `app/models/primekg_orm.py` - separate SQLAlchemy Base (SQLite-only,
  keeps pgvector's Postgres-only Vector type out of this schema)
- `app/primekg_db.py` - separate async session provider from `app/db.py`
- `scripts/load_primekg_sqlite.py` - new default loader (reuses the
  node-type filter and the node-before-edge flush-ordering fix from
  `scripts/load_primekg.py`)
- `app/generation/primekg_lookup.py` - rewritten to take two sessions
  (`db` for the Postgres taxonomy-category lookup, `primekg_db` for the
  actual SQLite/FTS5 query)
- `migrations/008_primekg.sql` - kept but marked superseded/optional, for
  anyone later moving PrimeKG to a paid Postgres tier instead

**A real bug was caught by testing against this**, not by inspection: the
first draft of the rewritten `lookup_primekg_facts` only fetched node
names for the FTS-matched nodes, not for the *other* endpoint of each
matched edge - so a fact like "Propofol treats Anesthesia induction" would
have silently rendered as "Propofol treats node#2" in production. A test
using real relational data (not a trivial single-node mock) caught this
immediately; fixed by fetching names for every node an edge references,
not just the matched ones.

**scripts/load_primekg.py (Postgres version) still exists** for anyone
later moving to a paid Postgres tier, but is no longer the default path.

- `[P]` = safe to run in parallel with other `[P]` tasks in the same phase (touches different files, no shared dependency).
- Every contract/integration test task MUST be written and MUST FAIL before its corresponding implementation task begins (TDD ordering, per `plan.md` Phase 2).
- File paths follow `plan.md`'s Project Structure section.

---

## Phase 3.1: Setup & Infrastructure
- [x] **T001** Scaffold monorepo structure: `backend/app/{ingestion,generation,taxonomy,quiz,disputes,mastery,models}`, `backend/tests/{contract,integration,unit}`, `backend/migrations`, `frontend/src/{pages,components,lib}`, `frontend/tests`
- [x] **T002** Initialize backend: FastAPI project, `pyproject.toml`, pytest config, linting (ruff/black)
- [x] **T003** [P] Initialize frontend: Next.js + TypeScript project, Vitest + React Testing Library config
- [x] **T004** [P] Provision Supabase project (Postgres + pgvector extension + Auth) and Upstash Redis instance; store connection strings as local `.env.example` placeholders (never committed with real values)
- [x] **T005** [P] Set up GitHub Actions workflow: run `pytest` and `vitest` on PR; deploy frontend to Vercel and backend to Fly.io on merge to `main`
- [x] **T006** Configure Fly.io app (`fly.toml`, Dockerfile for backend) and Vercel project settings for frontend
- [x] **T007** Wire Supabase Auth into frontend (sign-up/login) and backend (JWT verification middleware) per FR-020; confirm a resolved `user_id` is available to all authenticated routes

## Phase 3.2: Data Model & Migrations
- [x] **T008** Write Supabase/Postgres migration for `SourceResource` (id, name, type, license_status, ingestion_version, active flag)
- [x] **T009** [P] Write migration for `TaxonomyCategory` (id, name, parent_id, exam_blueprint_weight nullable, version)
- [x] **T010** [P] Write migration for `Question` (id, stem, options JSON w/ correctness flags, explanation, citation JSON non-null, taxonomy_category_id FK, status enum `warned`/`confirmed`, generation_metadata JSON [model, version, prompt_template], created_at, version)
- [x] **T011** [P] Write migration for `Dispute` (id, question_id FK, user_id, claimed_error, user_source, status enum, resolution_notes, pipeline_change_id nullable, created_at)
- [x] **T012** [P] Write migration for `PipelineChange` (id, dispute_id FK, description, changed_component, created_at)
- [x] **T013** [P] Write migration for `MasteryRecord` (id, user_id, sub_category_id FK, attempts, correctness_rate, consecutive_full_passes, last_attempt_at, mastery_status)
- [x] **T014** Apply migrations to a local/dev Supabase instance and verify schema via `\d` or equivalent; confirm `Question.citation` is DB-level non-null (Constitution II)

## Phase 3.3: Contract Tests (write first — MUST fail before Phase 3.4+ implementation)
- [x] **T015** [P] Contract test: `POST /resources` rejects ingestion when `license_status` is unresolved (`backend/tests/contract/test_license_gate.py`)
- [x] **T016** [P] Contract test: generated `Question` is never persisted without a resolvable citation (`backend/tests/contract/test_citation_required.py`)
- [x] **T017** [P] Contract test: item-writing validator rejects a candidate exceeding the 5% all/none-of-the-above cap for a quiz/category pool (`backend/tests/contract/test_mcq_validator_cap.py`)
- [x] **T018** [P] Contract test: `POST /disputes` returns 422 when `claimed_error` or `user_source` is missing (`backend/tests/contract/test_dispute_required_fields.py`)
- [x] **T019** [P] Contract test: resolving a dispute writes a `PipelineChange` row referencing the `Dispute` id (`backend/tests/contract/test_pipeline_change_logging.py`)
- [x] **T020** [P] Contract test: `POST /quiz/sessions` with `mode=comprehensive` samples sub-categories evenly by default (no user history) (`backend/tests/contract/test_comprehensive_even_default.py`)
- [x] **T021** [P] Contract test: mastery status flips to `mastered` only after two consecutive full passes with zero incorrect answers, and resets on any miss (`backend/tests/contract/test_mastery_threshold.py`)
- [x] **T022** [P] Contract test: mastered sub-category sampled at exactly 1/4 rate by default, and excluded entirely when the user's retention setting is set to exclude (`backend/tests/contract/test_retention_setting.py`)
- [x] **T023** [P] Contract test: `GET /quiz/sessions/{id}` reflects short-term memory only for the current session; a new session after app relaunch starts empty (`backend/tests/contract/test_session_scope.py`)
- [x] **T024** [P] Contract test: `GET /users/{id}/mastery` and `DELETE /users/{id}/mastery` behave per NFR-003 (view/export/reset)

## Phase 3.4: Ingestion & Licensing (implements T015)
- [x] **T025** Implement `SourceResource` model + repository (`backend/app/models/source_resource.py`)
- [x] **T026** Implement license gate check (`backend/app/ingestion/license_gate.py`) — blocks ingestion pipeline entry when `license_status` unresolved
- [x] **T027** Implement resource chunking + embedding job into pgvector (`backend/app/ingestion/chunk_and_embed.py`)
- [x] **T028** Implement `POST /resources` endpoint wiring T025–T027; confirm T015 passes

## Phase 3.5: Generation & Validator (implements T016, T017)
- [x] **T029** Implement retrieval interface over pgvector chunks (`backend/app/generation/retrieval.py`)
- [x] **T030** Implement PrimeKG fact-lookup interface (flattened Postgres tables per `plan.md`'s Phase 0 resolution) (`backend/app/generation/primekg_lookup.py`)
- [x] **T031** Implement generation prompt template encoding item-writing rules (single-best-answer, homogeneous distractors, negative-stem flagging) (`backend/app/generation/prompt_templates.py`)
- [x] **T032** Implement LLM call wrapper (Kimi K2.6 via NVIDIA's integrate API) that logs model/version/prompt template per generated item (`backend/app/generation/llm_client.py`) — done
- [x] **T033** Implement post-generation validator enforcing Principle V rules incl. the 5% all/none-of-the-above cap (`backend/app/generation/validator.py`); confirm T017 passes
- [x] **T034** Implement generation pipeline orchestration: retrieve → draft → validate → persist as `warned` (`backend/app/generation/pipeline.py`); confirm T016 passes
- [x] **T035** Implement batch/offline generation job entrypoint (CLI or scheduled task) for running the pipeline over an ingested resource

## Phase 3.6: Taxonomy
- [x] **T036** [P] Implement `TaxonomyCategory` model + repository (`backend/app/taxonomy/models.py`)
- [x] **T037** [P] Implement taxonomy CRUD + versioning endpoints (`backend/app/taxonomy/routes.py`)
- [x] **T038** Seed initial taxonomy matching the AA exam blueprint categories (`backend/migrations/seed_taxonomy.py`)

## Phase 3.7: Quiz Session & Sampler (implements T020, T023)
- [x] **T039** Implement short-term session client wrapping Upstash Redis (session id issued at app launch, no persistence across relaunch) (`backend/app/quiz/session_store.py`); confirm T023 passes
- [x] **T040** Implement category-scoped sampler (`backend/app/quiz/sampler_category.py`)
- [x] **T041** Implement comprehensive sampler defaulting to even distribution across sub-categories (`backend/app/quiz/sampler_comprehensive.py`); confirm T020 passes
- [x] **T042** Implement `POST /quiz/sessions` and `POST /quiz/sessions/{id}/answers` endpoints wiring T039–T041
- [x] **T043** Implement answer-response payload: correctness, citation-linked explanation, leading-distractor rationale, `warned`/`confirmed` notice

## Phase 3.8: Dispute & Pipeline-Change Logging (implements T018, T019)
- [x] **T044** Implement `Dispute` model + repository requiring `claimed_error` and `user_source` (`backend/app/disputes/repository.py`; ORM model already existed in `app/models/orm.py`)
- [x] **T045** Implement `POST /disputes` endpoint with required-field validation; confirm T018 passes (`backend/app/disputes/routes.py`)
- [x] **T046** Implement dispute resolution flow: auto-check against existing trusted sources where possible, else route to human review (`backend/app/disputes/resolution.py`)
- [x] **T047** Implement pipeline-correction application (prompt/retrieval/knowledge-base update) + `PipelineChange` logging; confirm T019 passes
- [x] **T048** Implement item status transition: disputed item reverts to `warned` pending resolution (FR-005) — done inside `create_dispute`

## Phase 3.9: Mastery & Retention (implements T021, T022, T024)
- [x] **T049** Implement `MasteryRecord` model + repository (ORM model in `backend/app/models/orm.py`; repository in `backend/app/mastery/repository.py`)
- [x] **T050** Implement mastery evaluation logic: two consecutive full passes, zero incorrect answers, reset on any miss (`backend/app/mastery/evaluator.py`); confirm T021 passes
- [x] **T051** Implement retention-sampling weighting (quarter rate default) and user-facing exclude-mastered setting (`backend/app/mastery/retention.py`); confirm T022 passes
- [x] **T052** Wire mastery weighting into both category and comprehensive samplers (update T040, T041) — comprehensive mode now consumes real `MasteryRecord` data; category mode now produces it, calling `record_pass_result` when a sub-category's full pool is served within a session
- [x] **T053** Implement `GET /users/{id}/mastery` and `DELETE /users/{id}/mastery` endpoints; confirm T024 passes

## Phase 3.10: Frontend
- [x] **T054** [P] Build category-selection page (`frontend/src/pages/categories.tsx`)
- [x] **T055** [P] Build comprehensive-quiz start page (`frontend/src/pages/comprehensive.tsx`)
- [x] **T056** Build quiz-taking flow: question display, answer submission, correctness/explanation/citation display, `warned` badge (`frontend/src/pages/quiz/[sessionId].tsx`)
- [x] **T057** [P] Build dispute submission form requiring both fields before enabling submit (`frontend/src/components/DisputeForm.tsx`)
- [x] **T058** [P] Build user stats/mastery view with view/reset controls and the retention (reduced-sampling vs. exclude) setting toggle (`frontend/src/pages/stats.tsx`)
- [x] **T059** Wire session-token handling client-side to in-memory-only state (no localStorage/sessionStorage), cleared on app exit (`frontend/src/lib/session.ts`)
- [x] **T060** Wire Supabase Auth sign-up/login pages and route guards (`frontend/src/pages/auth/*`, `frontend/src/components/RequireAuth.tsx`)

## Phase 3.11: Integration & Polish
- [x] **T061** Integration test: full flow — ingest resource → generate → take category quiz → dispute an item → resolve → verify pipeline-change logged (`backend/tests/integration/test_full_flow.py`)
- [x] **T062** Integration test: mastery progression across multiple simulated sessions drives sampler weighting as expected (`backend/tests/integration/test_mastery_progression.py`)
- [x] **T063** [P] Unit tests for validator edge cases (all/none-of-the-above cap boundary, negative-stem flagging) (`backend/tests/unit/test_validator_edge_cases.py`)
- [x] **T064** [P] Frontend integration test: dispute form blocks submission until both fields are filled (`frontend/tests/DisputeForm.test.tsx`)
- [x] **T065** Load/latency check against NFR-001 (citation displayed alongside answer with no extra lookup step) (`backend/tests/integration/test_answer_latency.py`)
- [x] **T066** Verify NFR-002/NFR-003 end-to-end: dispute audit trail is inspectable; user can export/delete their own long-term stats (`backend/tests/integration/test_audit_and_export.py`)
- [x] **T067** Run `quickstart.md` steps against a fresh environment as a final sanity check before considering the feature done

---

## Dependency Notes
- Phase 3.2 (migrations) blocks all of 3.3–3.9.
- Phase 3.3 (contract tests) MUST be written and failing before their paired implementation tasks in 3.4–3.9 begin.
- T033 (validator) blocks T034 (pipeline orchestration).
- T039 (session store) blocks T042 (quiz endpoints).
- T049–T050 (mastery model/evaluator) block T052 (wiring into samplers), which itself depends on T040/T041 already existing.
- Frontend tasks (3.10) depend on their corresponding backend endpoints being implemented (3.7–3.9) but are otherwise parallelizable with each other where marked `[P]`.
- T061–T062 depend on essentially all of 3.4–3.9 being complete.

## Traceability
Every task above is traceable to a spec requirement or constitution principle:
FR-001/I → T026, T034 · FR-002/II → T016, T034 · FR-003–FR-006/III → T044–T048
· FR-007/IV → T036–T038 · FR-008–FR-010/VI → T040–T043 · FR-011/V → T017, T033
· FR-012, FR-019/IX → T039, T023 · FR-013–FR-015a/IX → T049–T053 · FR-016,
NFR-003 → T053, T066 · FR-018/VII → T026 · FR-020 → T007, T060 ·
VIII (pipeline-change audit) → T019, T047, T066.
