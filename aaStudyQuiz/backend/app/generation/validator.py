"""
Post-generation validator enforcing Constitution Principle V (Defensible
MCQ Design). Runs against a batch of candidate questions destined for the
same quiz/category pool before any of them are persisted.
"""
import math

from app.models.schemas import QuestionCandidate


class ValidationError(Exception):
    pass


def trim_to_cap(batch: list[QuestionCandidate], max_share: float = 0.05) -> list[QuestionCandidate]:
    """Drops only as many all/none-of-the-above questions as it takes to meet the FR-011 cap."""
    if max_share >= 1:
        return batch
    plain = [q for q in batch if not q.is_all_none_of_above]
    flagged = [q for q in batch if q.is_all_none_of_above]
    allowed = math.floor(max_share * len(plain) / (1 - max_share) + 1e-9)
    return plain + flagged[:allowed]


def validate_batch(batch: list[QuestionCandidate], max_share: float = 0.05) -> None:
    """
    Raises ValidationError if the batch violates any Principle V rule.
    Currently enforces:
      - FR-011: all/none-of-the-above options may not be the correct answer
        for more than `max_share` of the batch.
    (Single-correct-answer and distractor-shape checks are enforced at the
    QuestionCandidate schema level via its field_validator.)
    """
    if not batch:
        return

    all_none_correct_count = sum(1 for q in batch if q.is_all_none_of_above)
    share = all_none_correct_count / len(batch)

    if share > max_share:
        raise ValidationError(
            f"all/none-of-the-above options are the correct answer for "
            f"{share:.1%} of this batch, exceeding the {max_share:.0%} cap "
            f"(Constitution V / FR-011)"
        )


def validate_single(candidate: QuestionCandidate) -> None:
    """Per-item checks that don't depend on batch composition."""
    if not candidate.citation.locator or not candidate.citation.source_resource_id:
        raise ValidationError("candidate is missing a resolvable citation (Constitution II)")

    options = candidate.options
    if len(options) != 4:
        raise ValidationError(f"question must have exactly 4 options, got {len(options)}")
    if any(not o.id.strip() or not o.text.strip() for o in options):
        raise ValidationError("option id/text must not be blank")
    ids = [o.id.strip() for o in options]
    if len(set(ids)) != len(ids):
        raise ValidationError(f"option ids must be unique, got {ids}")
