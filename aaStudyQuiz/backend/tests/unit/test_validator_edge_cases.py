"""
T063: validator edge cases beyond T017's happy-path/over-cap contract
tests (tests/contract/test_mcq_validator_cap.py) - boundary conditions on
the all/none-of-the-above cap (Constitution V, FR-011).
"""
import pytest

from app.generation.validator import ValidationError, trim_to_cap, validate_batch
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


# --- all/none-of-the-above cap boundary ---


def test_empty_batch_never_raises():
    validate_batch([], max_share=0.05)  # nothing to violate the cap with


def test_batch_with_zero_all_none_passes():
    batch = [_candidate("a") for _ in range(10)]
    validate_batch(batch, max_share=0.05)  # 0% - well under any cap


def test_single_item_batch_at_100_percent_exceeds_a_5_percent_cap():
    batch = [_candidate("d", is_all_none=True)]
    with pytest.raises(ValidationError, match="100.0%"):
        validate_batch(batch, max_share=0.05)


def test_single_item_batch_passes_a_100_percent_cap():
    # A max_share of 1.0 means "no cap in practice" - even an all-all/none
    # batch shouldn't raise, since share (1.0) is never > max_share (1.0).
    batch = [_candidate("d", is_all_none=True)]
    validate_batch(batch, max_share=1.0)


def test_custom_stricter_cap_rejects_what_default_cap_would_allow():
    # 1/20 = 5% passes the default 5% cap (see test_mcq_validator_cap.py's
    # boundary case) but should fail a stricter 1% cap.
    batch = [_candidate("d", is_all_none=True)] + [_candidate("a") for _ in range(19)]
    with pytest.raises(ValidationError):
        validate_batch(batch, max_share=0.01)


# --- trimming a batch down to the cap ---


@pytest.mark.parametrize(
    "plain,flagged,kept_flagged",
    [(19, 1, 1), (18, 1, 0), (38, 3, 2), (10, 0, 0), (0, 2, 0)],
)
def test_trim_keeps_every_plain_question_and_only_the_flagged_ones_the_cap_allows(plain, flagged, kept_flagged):
    batch = [_candidate("a") for _ in range(plain)] + [_candidate("d", is_all_none=True) for _ in range(flagged)]

    kept = trim_to_cap(batch, max_share=0.05)

    assert sum(q.is_all_none_of_above for q in kept) == kept_flagged
    assert len(kept) == plain + kept_flagged
    validate_batch(kept, max_share=0.05)  # the result always passes the check it was trimmed for


def test_trim_with_no_cap_keeps_everything():
    batch = [_candidate("d", is_all_none=True)]
    assert trim_to_cap(batch, max_share=1.0) == batch
