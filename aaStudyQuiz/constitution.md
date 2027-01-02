<!--
Sync Impact Report:
- Version: 2.0.0 → 2.1.0
- Status: Amendment (MINOR — Principle V guidance loosened, not removed)
- Principles changed:
  5. Defensible MCQ Design → now permits "all of the above" / "none of the
     above" options (previously banned outright), bounded by: every option
     independently sourced/gradable, not used to avoid writing a real
     distractor, and capped at a spec-defined max share of correct answers
- Sections added/changed: Core Principles (V rewritten)
- Templates requiring alignment: plan-template.md, spec-template.md,
  tasks-template.md (verify item-writing/validation logic reflects the
  bounded all/none-of-the-above allowance, including the max-share cap)
- Follow-up TODOs: define the spec-level max-share cap for all/none-of-the-
  above correct answers; define the confirmed-status promotion criteria and
  mastery threshold from the 2.0.0 amendment (still open)
-->

# AA Exam Prep Constitution

## Purpose

This project builds an AI-enabled study program that generates multiple-choice
questions (MCQs) for candidates preparing for the Anesthesia Assistant (AA)
certification exam. Questions are generated from a defined corpus of trusted
resources (lecture slides, study guides, and structured knowledge bases such
as PrimeKG) and must let a user trace every answer back to its source. This
constitution governs all specs, plans, and implementation work for the
project. Every feature spec and technical plan MUST demonstrate compliance
with these principles before implementation begins.

## Core Principles

### I. Source-Grounded Content Only
The system MUST NOT generate question stems, answer options, or explanations
from the model's general/parametric knowledge alone. Every generated item
MUST be derived from, and verifiable against, ingested project resources
(slides, study guides, PrimeKG or other approved knowledge bases). If the
retrieval/generation pipeline cannot ground a candidate question in a
specific source passage or knowledge-graph fact, that question MUST be
discarded or flagged for human authoring rather than published.
Rationale: This is exam-preparation content for a clinical certification;
unsupported or fabricated content directly undermines the product's purpose
and could mislead a candidate's understanding of patient-care material.

### II. Traceable Citations for Every Item
Every published question MUST carry a machine-readable and user-visible
citation identifying the exact source: document/deck name, slide or page
number or section heading, and (for knowledge-graph-derived facts) the
relevant PrimeKG node/edge identifiers. The correct answer AND each
distractor, where derived from a source, MUST be independently traceable.
Citations MUST be sufficient for a user to open the original resource and
confirm the answer without additional lookup. Items without a resolvable
citation MUST NOT ship to end users.
Rationale: The stated goal of the product is to let users validate the
correct answer against source material — this is a hard requirement, not a
nice-to-have.

### III. Source review, warnings and corrections
The existing bank remains available with warnings during gradual review, subject
to exclusions and disputes. New and revised questions MUST pass an independent
automated check against one active, cleared passage before release. A pass
does not confer confirmation or establish clinical accuracy. Open disputes,
unresolved reviews and withdrawals block release. A corrected version MUST
receive its own review, without human sign-off.
Generated content involving clinical facts, drug dosages, physiology,
pharmacology, or procedural detail MAY ship without prior SME gating, but
every such item MUST carry a visible "AI-generated — verify against the
cited source" warning until it has accumulated enough confirmation (see
below) to be marked "confirmed." The system MUST provide a structured path
for a user to dispute an item: the user MUST be able to state what they
believe is wrong AND supply their own supporting source (a citation, excerpt,
or reference) for the correction. A dispute is not a simple flag — it MUST
capture the claimed error and the user's evidence as structured data, not
free text alone. Disputed items MUST be pulled from the "confirmed" pool
back to "warned" status pending resolution. Once a correction is validated
(automatically against existing trusted sources, or by a reviewer), the
underlying generation pipeline MUST be updated — via prompt, retrieval index,
or knowledge-base correction — so future generations for that fact do not
repeat the error, and this update MUST be logged per Principle VIII's
change-tracking requirement. Ambiguous or source-contradicting disputes that
cannot be auto-resolved MUST be routed to human review.
Rationale: Certification-exam content still needs a strong accuracy
guarantee, but gating everything behind SME review before release does not
scale with an AI-generation pipeline. A visible warning plus a structured,
evidence-based correction loop keeps risk bounded while letting the system
improve continuously from real user- and source-backed feedback rather than
from unverified free-text complaints.

### IV. Exam-Aligned Taxonomy
All questions MUST be tagged against an explicit, versioned category taxonomy
that mirrors the AA certification exam's content/domain blueprint (e.g.,
pharmacology, equipment/machine checks, airway management, monitoring,
anesthesia delivery, patient safety, regulatory/legal). Category selection
and "comprehensive quiz" modes described in the product goal MUST be
implemented as queries over this taxonomy, not as separate/duplicated
content stores. Any new category introduced during content ingestion MUST be
added to the taxonomy definition before questions in that category can be
published.
Rationale: Consistent categorization is required for both the category-quiz
and comprehensive-quiz user flows, and for tracking exam-blueprint coverage
and gaps.

### V. Defensible MCQ Design
Generated MCQs MUST follow established item-writing standards unless a
documented exception is recorded in the spec:
- Exactly one best/correct answer per question, with distractors that are
  plausible, homogeneous in structure/length, and independently sourced or
  clearly derived. "All of the above" and "none of the above" options ARE
  permitted, but only when every other option is independently sourced and
  gradable on its own merits — they MUST NOT be used as a shortcut to avoid
  writing a fourth plausible distractor, and MUST NOT be the correct answer
  more than a spec-defined maximum share of the time to avoid pattern-based
  guessing.
- Stems MUST be answerable without seeing the options ("cover the options"
  test) wherever the source material supports it.
- Negatively-phrased stems (e.g., "which is NOT...") MUST be visually flagged
  and used sparingly.
- Explanations accompanying the answer MUST state *why* the correct option
  is correct and, where feasible, why the leading distractor is wrong, both
  tied to the citation.
Any generated item failing these checks MUST be rejected or sent to revision
rather than published as-is.
Rationale: Poorly constructed MCQs erode both learning value and exam
fidelity, regardless of whether the underlying facts are accurate. "All/none
of the above" options are allowed because the real AA certification exam
uses this format, but they carry a well-known risk of being answerable
through test-taking pattern recognition rather than domain knowledge, so
their use is bounded rather than banned outright.

### VI. Flexible Assessment Modes
The system MUST support (a) category-scoped quizzes, filtered by one or more
taxonomy tags, and (b) a comprehensive quiz mode that samples across the full
taxonomy in proportions that are configurable and, by default, reflective of
the real exam blueprint's weighting where that weighting is known and
documented. Mode selection, question sampling logic, and any
weighting/difficulty parameters MUST be specified explicitly in feature specs
— not left as implicit behavior of the generation pipeline.
Rationale: This is a named product requirement; ambiguity here would produce
inconsistent user experience and inconsistent exam-readiness signal.

### VII. Licensing & Data Integrity
The project MUST track the license/usage terms of every ingested resource
(lecture slides, study guides, PrimeKG, or any other knowledge base) and MUST
NOT redistribute copyrighted source material verbatim beyond the minimum
excerpt needed for citation display (e.g., a slide title/number, not a full
reproduced slide). Any resource with unclear or restrictive licensing MUST be
flagged and excluded from generation pipelines until resolved. No real
patient data or PHI may be ingested into the system under any circumstance.
Rationale: Protects the project legally and ethically, and keeps the
citation feature (Principle II) from becoming a copyright liability.

### VIII. Iterative Quality Assurance
The project MUST maintain version history for the question bank, taxonomy,
and generation pipeline so that quality regressions can be traced to a
specific change — including changes made in response to a Principle III
correction. Every correction resolved under Principle III MUST be recorded
as a versioned pipeline change, not just a per-item edit, so the same error
class does not silently recur elsewhere in the bank. Specs and plans MUST
include an explicit review/testing step for generated content — generation
is never considered "done" at first output, even under the warned-release
model in Principle III.
Rationale: AI-generated exam content quality drifts as source material and
models change; without versioned, traceable corrections, the same errors
resurface and the warned-release model in Principle III loses its value.

### IX. Adaptive Memory & Mastery Tracking
The system MUST maintain two distinct memory scopes:
- **Short-term (session) memory**: state scoped to a single quiz-taking
  session — questions already asked, answers given, elapsed time, and
  in-session performance — used to avoid immediate repeats and to drive
  within-session behavior (e.g., not re-asking an item just answered
  correctly). Session memory MUST NOT be assumed to persist once the session
  ends unless explicitly promoted to long-term memory.
- **Long-term (user) memory**: persistent, per-user statistics tracked at the
  taxonomy sub-category level (see Principle IV) — attempts, correctness
  rate, recency, and streaks — retained across sessions. Long-term memory
  MUST be the basis for adaptive selection: sub-categories where the user has
  not yet demonstrated mastery (per a documented, explicit mastery threshold
  defined in the relevant feature spec) MUST be weighted higher in both
  category-scoped and comprehensive quiz sampling until that threshold is
  met. Mastered sub-categories MUST still reappear at a reduced, spec-defined
  rate for retention/spaced-repetition purposes rather than being dropped
  entirely.
Both memory scopes MUST be specified explicitly in any feature spec touching
quiz generation or sequencing — what is stored, how long it is retained, and
how it influences question selection — rather than left as an implicit
property of the session or database layer. User statistics are personal data
and MUST be handled under the same data-integrity discipline as Principle
VII, including a way for a user to view or reset their own long-term stats.
Rationale: The product's value depends on steering the user toward the exam
sub-categories they haven't yet mastered, not just serving random or
purely-category-filtered questions; this requires a clear, auditable split
between per-session and durable, cross-session state.

## Content Pipeline Constraints

- Ingestion, retrieval, generation, and citation-resolution are treated as
  distinct pipeline stages in every technical plan; a plan MUST NOT collapse
  citation generation into an unverified post-hoc step.
- All AI-generated content MUST be reproducible: given the same source
  snapshot and taxonomy version, regenerating a question set should be
  traceable to the same inputs (prompts, retrieval queries, model/version
  used) for debugging and audit purposes.
- Any use of an LLM to generate or grade content MUST log the model name/
  version and prompt template used, alongside the generated item, for
  auditability.

## Governance

This constitution supersedes ad hoc practice for this project. All feature
specs (`/specify`), technical plans (`/plan`), and task breakdowns
(`/tasks`) MUST include a section confirming compliance with these
principles, or MUST document and justify any deviation explicitly.

**Amendment procedure**: Amendments require a written rationale, a version
bump per the policy below, and an update to this file's Sync Impact Report.
Backward-incompatible principle changes (e.g., removing the citation
requirement) require explicit sign-off noted in the amendment commit/PR.

**Versioning policy**: Semantic versioning for this document —
MAJOR for principle removal or redefinition that breaks prior compliance;
MINOR for a new principle or materially expanded guidance; PATCH for
wording, typo, or non-semantic clarifications.

**Compliance review**: Any pull request or generation-pipeline change
touching content generation, citation logic, or taxonomy MUST reference
which principle(s) it upholds. Reviewers should treat unresolved Principle
I–III violations as blocking.

**Version**: 2.1.0 | **Ratified**: 2026-07-21 | **Last Amended**: 2026-07-21
