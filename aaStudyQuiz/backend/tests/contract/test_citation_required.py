"""
T016 (Constitution II): a Question can never be persisted without a
resolvable citation. Enforced at the DB level via the `citation_not_empty`
CHECK constraint in migrations/003_question.sql, and at the application
level by app.generation.validator.validate_single (already unit-tested
implicitly via the QuestionCandidate schema, which requires citation as a
non-optional field).

The DB-level half of this contract needs a live Postgres instance to
exercise the CHECK constraint directly - skipped here without one.
"""
import os

import pytest

from app.generation.validator import ValidationError, validate_single
from app.models.schemas import Citation, GenerationMetadata, QuestionCandidate, QuestionOption


def test_application_level_rejects_missing_citation_locator():
    candidate = QuestionCandidate(
        stem="Sample stem?",
        options=[
            QuestionOption(id="a", text="A", is_correct=True),
            QuestionOption(id="b", text="B", is_correct=False),
        ],
        explanation="Because.",
        citation=Citation(source_resource_id="res-1", locator=""),  # empty locator
        taxonomy_category_id="cat-1",
        generation_metadata=GenerationMetadata(
            model="claude", model_version="sonnet-5", prompt_template_id="tpl-1", embedding_model="test-embed"
        ),
    )
    with pytest.raises(ValidationError, match="citation"):
        validate_single(candidate)


@pytest.mark.skipif(
    "DATABASE_URL" not in os.environ,
    reason="requires a live Postgres instance with migrations applied",
)
@pytest.mark.asyncio
async def test_db_level_check_constraint_rejects_empty_citation(db_session):
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    # First need a taxonomy_category row to satisfy the FK
    cat_result = await db_session.execute(
        text("INSERT INTO taxonomy_category (name) VALUES ('Test Category') RETURNING id")
    )
    category_id = cat_result.fetchone()[0]

    with pytest.raises(DBAPIError, match="citation_not_empty"):
        await db_session.execute(
            text(
                """
                INSERT INTO question
                    (stem, options, explanation, citation, taxonomy_category_id, generation_metadata)
                VALUES
                    (:stem, '[]'::jsonb, 'x', '{}'::jsonb, :cat_id, '{}'::jsonb)
                """
            ),
            {"stem": "Should be rejected - empty citation", "cat_id": category_id},
        )
