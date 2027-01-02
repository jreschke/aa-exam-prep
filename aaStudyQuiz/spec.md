# Feature Specification: AI-Generated, Source-Cited MCQ Quiz Experience

**Feature Branch**: `001-mcq-quiz-experience`
**Created**: 2026-07-21
**Status**: Draft
**Input**: Core product goal — generate high-quality, source-cited MCQs from
lecture slides, study guides, and PrimeKG for AA certification exam prep,
with category and comprehensive quiz modes, adaptive to user performance.
**Constitution**: v2.1.0

## Assumption
This spec covers the end-to-end MVP experience — ingest resources, generate
cited questions, let a user take category or comprehensive quizzes, dispute
an item, and have the system adapt future sessions to what the user hasn't
mastered. Later specs can split ingestion, authoring-review tooling, or
analytics dashboards into their own features; this one defines the seam
between them.

---

## User Scenarios & Testing

### Primary User Story
A candidate preparing for the AA certification exam opens the app, picks
either a specific category (e.g., "Airway Management") or a comprehensive
quiz, answers a set of multiple-choice questions, and after each answer sees
whether they were right, an explanation, and a citation back to the source
slide/guide/PrimeKG fact so they can verify it themselves. Over multiple
sessions, the app increasingly favors sub-categories the candidate hasn't
yet mastered, while still occasionally revisiting mastered material.

### Acceptance Scenarios
1. **Given** a user has never taken a quiz, **When** they select a category
   and start a quiz, **Then** they receive only questions tagged with that
   category, each with exactly one correct answer and a visible citation.
2. **Given** a user selects "comprehensive quiz," **When** the quiz is
   generated, **Then** questions are sampled evenly across all taxonomy
   sub-categories by default, adjusted by the user's mastery-based
   weighting (unmastered sub-categories weighted up; mastered ones sampled
   at the reduced rate or excluded, per the user's retention setting).
3. **Given** a user answers a question, **When** the answer is submitted,
   **Then** the system immediately shows correct/incorrect, an explanation
   referencing the citation, and the item's "AI-generated — verify against
   source" warning if it has not yet reached "confirmed" status.
4. **Given** a user believes a question or answer is wrong, **When** they
   open the dispute flow, **Then** they must provide both what they believe
   is incorrect and their own supporting source before the dispute can be
   submitted; the item is marked "warned" (if not already) pending
   resolution.
5. **Given** a dispute is resolved as valid, **When** the pipeline is
   updated, **Then** future generations for that fact no longer repeat the
   error, and the correction is recorded as a versioned pipeline change.
6. **Given** a user has completed multiple sessions and consistently missed
   questions in a sub-category, **When** they start their next quiz (category
   or comprehensive), **Then** that sub-category is sampled at a higher rate
   until the mastery threshold is met.
7. **Given** a user has demonstrated mastery of a sub-category (two
   consecutive full passes with no incorrect answers), **When** they take
   subsequent quizzes, **Then** that sub-category appears at one-quarter the
   sampling rate of unmastered categories by default, unless the user has
   set their retention preference to exclude mastered categories entirely.
8. **Given** a user closes the app mid-quiz, **When** they return within the
   same session window, **Then** session memory resumes without repeating
   already-answered questions; **When** the session has expired, **Then** a
   new session starts and prior in-session state is not assumed to persist.

### Edge Cases
- What happens when a category has too few source-grounded questions to fill
  a requested quiz length? → System MUST notify the user rather than
  silently reusing questions or filling with ungrounded content (Principle
  I).
- What happens when two disputes on the same item conflict with each other
  (different users, different claimed corrections)? → Routed to human
  review per Principle III; MUST NOT auto-resolve based on dispute volume
  alone.
- What happens when a resource (slide deck, study guide) is updated or
  removed after questions were generated from it? → Questions citing the
  removed/changed source MUST be re-flagged as "warned" and re-validated,
  not left citing a stale source silently.
- What happens if a user has zero attempt history for a whole category
  (first-ever session)? → Treated as unmastered for sampling purposes, not
  excluded or under-weighted.

---

## Requirements

### Functional Requirements
- **FR-001**: System MUST generate MCQs only from ingested, approved
  resources (lecture slides, study guides, PrimeKG); no item may ship
  without a resolvable source citation (Constitution I, II).
- **FR-002**: Each question MUST store a citation identifying source
  document/deck name, slide/page/section locator, and, where derived from
  PrimeKG, the relevant node/edge identifiers.
- **FR-003**: Each question has a status of `warned`, `confirmed` or `excluded`.
  New AI-generated items default to `warned` and display a visible
  "AI-generated — verify against source" notice until promoted.
- **FR-004**: System MUST provide a structured dispute flow requiring (a) the
  claimed error and (b) the user's own supporting source before submission;
  free-text-only disputes are not accepted as complete.
- **FR-005**: A disputed item MUST return to `warned` status (if not already)
  and remain outside quizzes until resolved. Exclusions remain in force.
  Only original bank versions awaiting audit or independently source-checked
  versions can be served. Automated approval preserves the AI warning.
  A version changed or withdrawn during a quiz receives no grade. Replace it
  when possible, otherwise reduce the denominator and notify the student.
- **FR-006**: When a dispute is validated, the generation pipeline (prompt,
  retrieval index, or knowledge-base entry) MUST be corrected, and the
  correction MUST be recorded as a versioned pipeline change (Constitution
  VIII).
- **FR-007**: System MUST maintain an explicit, versioned category taxonomy
  aligned to the AA exam blueprint; every question MUST be tagged to at
  least one taxonomy sub-category.
- **FR-008**: Users MUST be able to start a quiz scoped to one or more
  categories, or a comprehensive quiz sampling across the full taxonomy.
- **FR-009**: Comprehensive quiz sampling MUST default to an even
  distribution across all taxonomy sub-categories. On top of this even
  baseline, mastery-based weighting (FR-014, FR-015, FR-015a) still applies:
  unmastered sub-categories are weighted up and mastered ones sampled at the
  reduced (or excluded) rate per the user's retention setting. Exam-
  blueprint-weighted sampling, if blueprint data becomes available, is an
  optional mode a user may select instead of the even default — not the
  default itself.
- **FR-010**: Each answered question MUST return correctness, an explanation
  tied to the citation, and (if applicable) why the leading distractor is
  wrong.
- **FR-011**: "All of the above" / "none of the above" options are permitted
  only when every other option is independently sourced and gradable on its
  own. Across any given quiz or category pool, such options MUST NOT be the
  correct answer for more than 5% of questions.
- **FR-012**: System MUST maintain short-term session memory (in-progress
  quiz state: questions asked, answers given, elapsed time) that is not
  assumed to persist once a session ends unless explicitly promoted.
- **FR-013**: System MUST maintain long-term, per-user, per-sub-category
  statistics (attempts, correctness rate, recency, streaks) that persist
  across sessions.
- **FR-014**: System MUST use long-term memory to weight sub-category
  sampling toward unmastered material in both category and comprehensive
  quiz modes. A sub-category is considered **mastered** when the user has
  correctly answered every distinct question they have been served in that
  sub-category across two consecutive full passes (i.e., two consecutive
  times through the sub-category's question pool with no incorrect answers).
  An incorrect answer at any point resets progress toward mastery for that
  sub-category.
- **FR-015**: Mastered sub-categories MUST still reappear for
  retention/spaced-repetition purposes, sampled at one-quarter (25%) of the
  rate they would receive if still unmastered, by default.
- **FR-015a**: Users MUST be able to toggle, via a setting, whether mastered
  sub-categories are included in future sampling at the reduced (quarter)
  rate or excluded from sampling entirely once mastered. Default is
  reduced-rate sampling (opted in).
- **FR-016**: Users MUST be able to view and reset their own long-term
  statistics.
- **FR-017**: System MUST log, per generated item, the model/version and
  prompt template used, for auditability (Constitution, Content Pipeline
  Constraints).
- **FR-018**: System MUST track license/usage terms per ingested resource
  and MUST exclude any resource with unresolved licensing from generation
  until cleared; no PHI may be ingested.
- **FR-019**: Refresh restores an authenticated learner’s current question,
  option order and pending feedback in the same tab. A fresh tab starts
  empty. Browser session restoration can reopen a tab with its marker.
  Explicit exit and sign-out clear the marker. Server recovery state expires
  after seven days without a save. Durable answers remain until reset.
- **FR-019a**: Both modes retain the displayed revision, shuffled options,
  selected choice, topic, server time and original outcome for each accepted
  submission. A confirmed invalid version leaves both score counts and all
  mastery calculations. Preserve its original result, reason and adjustment
  time. An empty result is unscored. Pending reviews and edits alone do not
  void answers. Pre-history summaries are preserved as originally recorded.
  Users may export or reset their own entire history.

### Non-Functional Requirements
- **NFR-001**: Citation resolution MUST be fast enough to display alongside
  the answer without a separate user-initiated lookup step (no defined SLA
  yet — target to be set in the technical plan).
- **NFR-002**: Dispute submissions and pipeline corrections MUST be
  auditable after the fact (who disputed what, what evidence was given, what
  changed).
- **NFR-003**: Long-term user statistics MUST be exportable/deletable by the
  user on request, consistent with treating them as personal data
  (Constitution VII, IX).

- **FR-020**: The feature depends on a lightweight user-identity/auth layer
  existing (sign-up, login, session-to-user mapping) since `MasteryRecord`,
  `Dispute`, and `QuizSession` are all scoped per user. Full auth UX
  (password reset, SSO, etc.) is out of scope for this spec, but a resolved
  `user_id` MUST be available to every quiz/dispute/mastery operation before
  this feature can be used end-to-end.

### Key Entities
- **User**: identity reference (id, auth provider), used as the scoping key
  for `QuizSession`, `MasteryRecord`, and `Dispute`. Managed by an external
  auth layer (out of scope here — see FR-020).
- **Question**: stem, options (with correctness flags), explanation,
  citation(s), taxonomy tag(s), status (`warned`/`confirmed`), generation
  metadata (model/version/prompt template), version history.
- **Source Resource**: file/deck/guide or PrimeKG reference, license/usage
  terms, ingestion version, active/excluded flag.
- **Taxonomy Category**: name, parent/sub-category relationships, exam-
  blueprint weighting (if known), version.
- **Dispute**: disputed question reference, claimed error, user-supplied
  source, status (open/resolved/rejected), resolution notes, resulting
  pipeline-change reference (if any).
- **Quiz Session (short-term)**: user reference, mode (category/
  comprehensive), questions served, answers given, timestamps, expiry state.
- **User Mastery Record (long-term)**: user reference, sub-category,
  attempts, correctness rate, recency, streak, mastery status.

---

## Review & Acceptance Checklist

### Content Quality
- [x] No implementation detail (language, framework, storage engine) leaks
      into requirements
- [x] Focused on user value and observable behavior
- [x] All mandatory sections completed

### Constitution Alignment
- [x] I — Source-Grounded Content Only: FR-001
- [x] II — Traceable Citations: FR-002
- [x] III — Warned Release & User-Sourced Correction: FR-003–FR-006
- [x] IV — Exam-Aligned Taxonomy: FR-007
- [x] V — Defensible MCQ Design (incl. all/none-of-the-above bound): FR-010,
      FR-011
- [x] VI — Flexible Assessment Modes: FR-008, FR-009
- [x] VII — Licensing & Data Integrity: FR-018, NFR-003
- [x] VIII — Iterative QA / versioned corrections: FR-006, NFR-002
- [x] IX — Adaptive Memory & Mastery Tracking: FR-012–FR-016

### Requirement Completeness
- [x] All `[NEEDS CLARIFICATION]` markers resolved (FR-009 comprehensive
      quiz default, FR-011 max-share cap, FR-014 mastery threshold, FR-015
      retention rate, and FR-019 session-expiry definition are all now
      resolved)
- [x] Requirements are testable and unambiguous where not marked
- [x] Success criteria are measurable (see below)
- [x] Scope is bounded (MVP quiz experience; ingestion tooling and analytics
      dashboards deferred)

### Success Criteria (measurable, not yet target-valued)
- **SC-001**: % of generated questions that fail citation resolution at
  publish time (target: 0%, since ungrounded items must never ship).
- **SC-002**: Median time from dispute submission to resolution.
- **SC-003**: Recurrence rate of the same disputed error after a correction
  is applied (target: 0 repeat occurrences post-fix).
- **SC-004**: % of quiz sessions where sampling correctly favors
  below-threshold sub-categories over mastered ones (validated against the
  mastery threshold once defined).
- **SC-005**: User-reported clarity of citations (can they locate the source
  from the citation alone) — measured via periodic user feedback, target
  threshold TBD.

---

## Out of Scope (this spec)
- Resource ingestion pipeline internals (parsing slides/guides into a
  retrievable store) — separate spec.
- SME/reviewer tooling UI for resolving disputes — separate spec.
- Analytics dashboards beyond the user's own stats view — separate spec.
- Payment and general account-management UX (password reset, profile
  settings) — a minimal identity/auth layer is a hard dependency per
  FR-020, but building it out is a separate spec.

## Open Questions
None outstanding — all clarifications from the initial draft are resolved
below.

## Resolved
- All/none-of-the-above correct-answer cap: 5% of a quiz/category pool
  (FR-011).
- Mastery threshold: two consecutive full passes through a sub-category's
  question pool with no incorrect answers (FR-014).
- Mastered sub-category retention sampling: quarter rate by default, with a
  user-facing setting to exclude entirely instead (FR-015, FR-015a).
- Session recovery follows FR-019.
- Comprehensive quiz default distribution: even across all sub-categories,
  with mastery-based weighting layered on top and exam-blueprint weighting
  offered only as an optional, non-default mode (FR-009).
