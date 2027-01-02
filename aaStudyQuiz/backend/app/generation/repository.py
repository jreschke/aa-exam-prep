"""
Persists a validated QuestionCandidate as a Question row with status
'warned' (Constitution III - every AI-generated item awaits review with a warning by
default, never pre-confirmed).
"""
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.orm import Question
from app.models.schemas import QuestionCandidate


async def persist_candidate(db: AsyncSession, candidate: QuestionCandidate) -> Question:
    question = Question(
        stem=candidate.stem,
        options=[opt.model_dump() for opt in candidate.options],
        explanation=candidate.explanation,
        citation=candidate.citation.model_dump(),
        taxonomy_category_id=candidate.taxonomy_category_id,
        status="warned",
        review_state="pending",
        generation_metadata=candidate.generation_metadata.model_dump(),
        is_all_none_of_above=candidate.is_all_none_of_above,
    )
    db.add(question)
    await db.commit()
    await db.refresh(question)
    return question


async def used_chunk_keys(db: AsyncSession, taxonomy_category_id: uuid.UUID) -> set[tuple[str, str]]:
    """
    (source_resource_id, locator) pairs already cited by a persisted
    question in this category - i.e. chunks already used to ground a
    question. A repeat scripts/generate_batch.py run for a category that
    already has questions re-issues the same retrieval query (the category
    name) against an unchanged corpus and gets the same top-ranked chunks
    back; without this, that produces near-duplicate questions of ones
    that already exist. Callers pass this to generate_question_candidate's
    exclude_chunk_keys to steer generation toward not-yet-used material.
    """
    result = await db.execute(select(Question.citation).where(Question.taxonomy_category_id == taxonomy_category_id))
    return {(citation["source_resource_id"], citation["locator"]) for citation in result.scalars().all()}
