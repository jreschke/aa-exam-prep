"""
T017 (Constitution V / FR-011): the item-writing validator must reject a
batch of candidate questions where "all of the above" / "none of the
above" options make up more than 5% of the correct answers in a given
quiz/category pool.
"""
import pytest

from app.generation.validator import ValidationError, validate_batch
from app.models.schemas import Citation, GenerationMetadata, QuestionCandidate, QuestionOption


def _candidate(correct_option: str, is_all_none: bool = False) -> QuestionCandidate:
    options = [
        QuestionOption(id="a", text="Option A", is_correct=correct_option == "a"),
        QuestionOption(id="b", text="Option B", is_correct=correct_option == "b"),
        QuestionOption(id="c", text="Option C", is_correct=correct_option == "c"),
        QuestionOption(id="d", text="All of the above", is_correct=correct_option == "d"),
    ]
    return QuestionCandidate(
        stem="Sample stem?",
        options=options,
        explanation="Because.",
        citation=Citation(source_resource_id="res-1", locator="slide 4"),
        taxonomy_category_id="cat-1",
        generation_metadata=GenerationMetadata(
            model="claude", model_version="sonnet-5", prompt_template_id="tpl-1", embedding_model="test-embed"
        ),
        is_all_none_of_above=is_all_none,
    )


def test_batch_under_cap_passes():
    # 1 out of 20 = 5% exactly -> at the boundary, should pass
    batch = [_candidate("d", is_all_none=True)] + [_candidate("a") for _ in range(19)]
    validate_batch(batch, max_share=0.05)  # should not raise


def test_batch_over_cap_rejected():
    # 2 out of 20 = 10% -> exceeds 5% cap, should raise
    batch = [_candidate("d", is_all_none=True) for _ in range(2)] + [
        _candidate("a") for _ in range(18)
    ]
    with pytest.raises(ValidationError, match="all/none-of-the-above"):
        validate_batch(batch, max_share=0.05)


def test_single_question_not_exactly_one_correct_rejected():
    with pytest.raises(Exception):
        QuestionCandidate(
            stem="Bad stem",
            options=[
                QuestionOption(id="a", text="A", is_correct=True),
                QuestionOption(id="b", text="B", is_correct=True),
            ],
            explanation="x",
            citation=Citation(source_resource_id="res-1", locator="slide 1"),
            taxonomy_category_id="cat-1",
            generation_metadata=GenerationMetadata(
                model="claude", model_version="sonnet-5", prompt_template_id="tpl-1", embedding_model="test-embed"
            ),
        )
