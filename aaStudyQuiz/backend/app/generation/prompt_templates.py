"""
Generation prompt template (T031). Encodes Constitution Principle V's
item-writing rules directly into the instructions given to the model, so
the validator (T033) is a backstop rather than the only line of defense.

MCQ_GENERATION_TEMPLATE_ID must be bumped (e.g. to "mcq-gen-v4") any time
the prompt text changes meaningfully, since it's logged into every
generated item's generation_metadata for auditability (Constitution's
Content Pipeline Constraints / FR-017) - a silent edit here would break
that traceability.
"""

from app.generation.primekg_lookup import PrimeKGFact

MCQ_GENERATION_TEMPLATE_ID = "mcq-gen-v4"

_TEMPLATE = """\
You are generating a single multiple-choice question for an Anesthesia \
Assistant (AA) certification exam study tool. The question MUST be based \
ONLY on the source material below (and the related facts, if any are \
listed) - do not introduce any fact, dosage, or detail that is not \
present in one of those.

Source material (category: {taxonomy_category}):
---
{source_text}
---
{facts_block}
Write one multiple-choice question following these rules exactly:
Test entry-level CAA knowledge or reasoning in anesthesia practice. Prefer a concise,
self-contained patient scenario when supported by the source. Ask for a decision,
interpretation or relevant mechanism. Never test the course, presenter, reading list,
slide sequence or learning objectives. Never refer to a missing image or "the source".
1. The question must have exactly one best/correct answer.
2. Write four options. All distractors must be plausible, similar in \
length and structure to the correct answer, and must not be obviously \
wrong on grammar or phrasing alone.
3. Do not use "all of the above" or "none of the above" unless every other \
option is independently correct/incorrect on its own merits.
4. Avoid negatively-phrased stems (e.g. "which is NOT...") unless there is \
no clearer way to ask the question.
5. Write a short explanation for why the correct answer is correct, \
referencing the source material.
6. If you drew on any of the numbered related facts above, list their \
numbers in "primekg_facts_used"; otherwise leave it an empty list.

Respond with ONLY a JSON object matching this shape, no other text:
{{
  "stem": "...",
  "options": [
    {{"id": "a", "text": "...", "is_correct": true}},
    {{"id": "b", "text": "...", "is_correct": false}},
    {{"id": "c", "text": "...", "is_correct": false}},
    {{"id": "d", "text": "...", "is_correct": false}}
  ],
  "explanation": "...",
  "is_all_none_of_above": false,
  "primekg_facts_used": []
}}
"""


def render_mcq_prompt(
    source_text: str, taxonomy_category: str, primekg_facts: list[PrimeKGFact] | None = None
) -> str:
    facts_block = ""
    if primekg_facts:
        numbered = "\n".join(f"{i}. {fact.description}" for i, fact in enumerate(primekg_facts, start=1))
        facts_block = f"\nRelated facts from the knowledge graph (optional context - use only if directly relevant):\n{numbered}\n"
    return _TEMPLATE.format(source_text=source_text, taxonomy_category=taxonomy_category, facts_block=facts_block)
