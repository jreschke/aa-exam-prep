"""
Question repair via a separate writer model - takes a judge-flagged question plus
the judge's own critique and produces a corrected version, grounded in the
same source material as the original (not the judge's summary of it, to
avoid compounding paraphrase drift). Uses a separate model with the same structured-outputs approach as
judge.py to avoid relying on a prompt-only "respond with ONLY JSON"
instruction.
"""

import json
import uuid
from dataclasses import dataclass

from anthropic import Anthropic
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.evaluation.prompt_templates import MCQ_FIX_TEMPLATE_ID, render_fix_prompt
from app.models.orm import ResourceChunk, SourceResource

FIX_MODEL = "claude-sonnet-5"

_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "stem": {"type": "string"},
        "options": {
            "type": "array",
            "minItems": 4,
            "maxItems": 4,
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "text": {"type": "string"},
                    "is_correct": {"type": "boolean"},
                },
                "required": ["id", "text", "is_correct"],
                "additionalProperties": False,
            },
        },
        "explanation": {"type": "string"},
        "is_all_none_of_above": {"type": "boolean"},
    },
    "required": ["stem", "options", "explanation", "is_all_none_of_above"],
    "additionalProperties": False,
}


@dataclass
class FixResult:
    stem: str
    options: list[dict]
    explanation: str
    is_all_none_of_above: bool
    model: str
    prompt_template_id: str


def _review_notes(evaluation) -> str:
    notes = []
    if evaluation.has_incorrect_answer:
        notes.append("- The marked correct answer is wrong or inconsistent with the explanation.")
    if evaluation.too_easy:
        notes.append("- The question is too easy/low-value for exam prep.")
    if evaluation.poorly_written:
        notes.append("- The stem or options are poorly written or confusing.")
    if evaluation.reasoning:
        notes.append(f"- Reviewer's specific note: {evaluation.reasoning}")
    return "\n".join(notes)


async def _find_source_text(db: AsyncSession, citation: dict) -> str | None:
    try:
        resource_id = uuid.UUID(str(citation.get("source_resource_id")))
    except (AttributeError, ValueError):
        return None
    locator = citation.get("locator")
    if not isinstance(locator, str) or not locator.strip():
        return None
    stmt = (
        select(ResourceChunk.chunk_text)
        .join(SourceResource)
        .where(
            ResourceChunk.source_resource_id == resource_id,
            ResourceChunk.locator == locator,
            SourceResource.is_active.is_(True),
            SourceResource.license_status == "cleared",
        )
        .limit(2)
    )
    matches = (await db.scalars(stmt)).all()
    return matches[0] if len(matches) == 1 and matches[0].strip() else None


async def fix_question(
    db: AsyncSession, question, evaluation, taxonomy_category_name: str
) -> FixResult | None:
    """Returns None if no source material could be found to ground the fix in."""
    source_text = await _find_source_text(db, question.citation)
    await db.commit()
    if source_text is None:
        return None

    prompt = render_fix_prompt(
        stem=question.stem,
        options=question.options,
        explanation=question.explanation,
        source_text=source_text,
        taxonomy_category=taxonomy_category_name,
        review_notes=_review_notes(evaluation),
    )

    if settings.review_provider == "openrouter":
        from app.evaluation.judge import openrouter_output, reviewer_model

        model = "openai/gpt-5-mini"
        reviewer_model({"fixed_by_model": model})
        parsed = json.loads(openrouter_output(prompt, model, _RESPONSE_SCHEMA, "question_repair"))
        return FixResult(**parsed, model=model, prompt_template_id=MCQ_FIX_TEMPLATE_ID)

    client = Anthropic(api_key=settings.anthropic_api_key, timeout=60, max_retries=2)
    response = client.messages.create(
        model=FIX_MODEL,
        # Sonnet 5 spends a chunk of this budget on unrequested extended
        # thinking before it ever writes the JSON (confirmed empirically:
        # a 1536 budget left only ~340 tokens for output after ~1200 went
        # to thinking, truncating the JSON mid-string on most real
        # questions). Sized generously so thinking + a full stem/4
        # options/explanation/citation response both fit.
        max_tokens=4096,
        messages=[{"role": "user", "content": prompt}],
        output_config={"format": {"type": "json_schema", "schema": _RESPONSE_SCHEMA}},
    )
    content = next((block.text for block in response.content if block.type == "text"), None)
    if content is None:
        raise ValueError(f"no text block in fixer response (stop_reason={response.stop_reason})")
    parsed = json.loads(content)

    return FixResult(
        stem=parsed["stem"],
        options=parsed["options"],
        explanation=parsed["explanation"],
        is_all_none_of_above=parsed["is_all_none_of_above"],
        model=FIX_MODEL,
        prompt_template_id=MCQ_FIX_TEMPLATE_ID,
    )
