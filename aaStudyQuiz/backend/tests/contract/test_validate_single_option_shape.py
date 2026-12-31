"""
validate_single's option-shape checks - the single choke point both
app.generation.pipeline and scripts/run_fix.py call before persisting a
question. Guards against a real bug found in production: the fixer
(scripts/run_fix.py) appended a spurious 5th option - duplicate id, blank
id, or blank text - to 43 already-persisted questions with nothing
rejecting the malformed shape.
"""
import pytest

from app.generation.validator import ValidationError, validate_single
from app.models.schemas import Citation, GenerationMetadata, QuestionCandidate, QuestionOption

_CITATION = Citation(source_resource_id="res-1", locator="slide 4")
_METADATA = GenerationMetadata(model="claude", model_version="sonnet-5", prompt_template_id="tpl-1", embedding_model="test-embed")


def _candidate(options: list[QuestionOption]) -> QuestionCandidate:
    return QuestionCandidate(
        stem="Sample stem?",
        options=options,
        explanation="Because.",
        citation=_CITATION,
        taxonomy_category_id="cat-1",
        generation_metadata=_METADATA,
    )


def test_four_clean_options_passes():
    candidate = _candidate(
        [
            QuestionOption(id="a", text="Option A", is_correct=True),
            QuestionOption(id="b", text="Option B", is_correct=False),
            QuestionOption(id="c", text="Option C", is_correct=False),
            QuestionOption(id="d", text="Option D", is_correct=False),
        ]
    )
    validate_single(candidate)  # should not raise


def test_wrong_option_count_rejected():
    candidate = _candidate(
        [
            QuestionOption(id="a", text="Option A", is_correct=True),
            QuestionOption(id="b", text="Option B", is_correct=False),
            QuestionOption(id="c", text="Option C", is_correct=False),
            QuestionOption(id="d", text="Option D", is_correct=False),
            QuestionOption(id="e", text="Option E", is_correct=False),
        ]
    )
    with pytest.raises(ValidationError, match="exactly 4 options"):
        validate_single(candidate)


def test_blank_option_text_rejected():
    candidate = _candidate(
        [
            QuestionOption(id="a", text="Option A", is_correct=True),
            QuestionOption(id="b", text="Option B", is_correct=False),
            QuestionOption(id="c", text="Option C", is_correct=False),
            QuestionOption(id="d", text="  ", is_correct=False),
        ]
    )
    with pytest.raises(ValidationError, match="blank"):
        validate_single(candidate)


def test_blank_option_id_rejected():
    candidate = _candidate(
        [
            QuestionOption(id="a", text="Option A", is_correct=True),
            QuestionOption(id="b", text="Option B", is_correct=False),
            QuestionOption(id="c", text="Option C", is_correct=False),
            QuestionOption(id="", text="Option D", is_correct=False),
        ]
    )
    with pytest.raises(ValidationError, match="blank"):
        validate_single(candidate)


def test_duplicate_option_ids_rejected():
    candidate = _candidate(
        [
            QuestionOption(id="a", text="Option A", is_correct=True),
            QuestionOption(id="b", text="Option B", is_correct=False),
            QuestionOption(id="c", text="Option C", is_correct=False),
            QuestionOption(id="a", text="Option D", is_correct=False),
        ]
    )
    with pytest.raises(ValidationError, match="unique"):
        validate_single(candidate)
