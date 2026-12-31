"""
Category-scoped sampler (T040). Guarantees a "full pass" through a
sub-category's question pool serves every question exactly once - this
matters directly for FR-014's mastery definition (two consecutive full
passes with zero misses), which would be ambiguous if a pass could skip or
repeat a question.
"""
import random


def build_pass_order(question_pool_ids: list[str]) -> list[str]:
    """Returns a shuffled ordering covering every id in the pool exactly once."""
    order = list(question_pool_ids)
    random.shuffle(order)
    return order


def next_unserved_question(pass_order: list[str], served_ids: list[str]) -> str | None:
    """
    Returns the next question id in `pass_order` not yet present in
    `served_ids`, or None if every question in the pass has been served
    (i.e. the pass is complete). Iterates `pass_order` rather than assuming
    `served_ids` is a prefix of it, since served order should follow
    pass_order but this stays correct even if it doesn't.
    """
    served = set(served_ids)
    for question_id in pass_order:
        if question_id not in served:
            return question_id
    return None


def full_pass_complete_for_category(
    question_categories: dict[str, str], sub_category_id: str, served_ids: list[str]
) -> bool:
    """
    True once every question this session pulled from `sub_category_id`
    has been served (T052 / FR-014). `question_categories` maps every
    question id in the session's pool to its sub-category, built at
    session-creation time from the same full-pool fetch build_pass_order
    shuffled - so this reflects "served everything in the pool", not just
    "served everything so far offered".
    """
    served = set(served_ids)
    pool = [qid for qid, cat in question_categories.items() if cat == sub_category_id]
    return bool(pool) and all(qid in served for qid in pool)


def pass_was_perfect_for_category(
    question_categories: dict[str, str], sub_category_id: str, answers: list[dict]
) -> bool:
    """True iff every answer recorded for questions in this sub-category was correct."""
    relevant = [a for a in answers if question_categories.get(a["question_id"]) == sub_category_id]
    return bool(relevant) and all(a["is_correct"] for a in relevant)


def correct_count_for_category(
    question_categories: dict[str, str], sub_category_id: str, answers: list[dict]
) -> int:
    """
    Number of correct answers recorded for this sub-category, regardless of
    whether the pass overall was perfect - drives MasteryRecord.correct_count
    (the accuracy stat), which is a separate concern from consecutive_full_passes
    (the mastery streak, gated on pass_was_perfect_for_category above).
    """
    return sum(
        1 for a in answers if question_categories.get(a["question_id"]) == sub_category_id and a["is_correct"]
    )
