"""
T040: category-scoped sampler. FR-014 defines mastery as two consecutive
FULL PASSES through a sub-category's question pool with zero misses - so
the sampler's job isn't just "pick a random question," it has to guarantee
every question in the pool is served exactly once per pass (no repeats
within a pass, no early termination that would make "full pass" ambiguous).
"""
from app.quiz.sampler_category import (
    build_pass_order,
    correct_count_for_category,
    full_pass_complete_for_category,
    next_unserved_question,
    pass_was_perfect_for_category,
)


def test_pass_order_contains_every_question_exactly_once():
    pool = ["q1", "q2", "q3", "q4", "q5"]
    order = build_pass_order(pool)

    assert sorted(order) == sorted(pool)
    assert len(order) == len(pool)


def test_pass_order_is_shuffled_not_identity():
    # Not a strict guarantee (shuffle could coincidentally match), but with
    # a big enough pool, an unshuffled implementation would fail this
    # essentially every run - a real smoke test for "did we forget to shuffle"
    pool = [f"q{i}" for i in range(50)]
    order = build_pass_order(pool)
    assert order != pool


def test_next_unserved_returns_first_not_yet_served():
    order = ["q1", "q2", "q3"]
    assert next_unserved_question(order, served_ids=[]) == "q1"
    assert next_unserved_question(order, served_ids=["q1"]) == "q2"
    assert next_unserved_question(order, served_ids=["q1", "q2"]) == "q3"


def test_next_unserved_returns_none_when_pass_complete():
    order = ["q1", "q2"]
    assert next_unserved_question(order, served_ids=["q1", "q2"]) is None


def test_next_unserved_handles_out_of_order_served_ids():
    # served_ids reflects actual answer order, which may not match pass_order
    # if a client somehow answers oddly - the sampler should still pick the
    # next item in pass_order that hasn't been served, regardless of order
    order = ["q1", "q2", "q3"]
    assert next_unserved_question(order, served_ids=["q2"]) == "q1"


def test_empty_pool_yields_empty_order_and_no_next_question():
    assert build_pass_order([]) == []
    assert next_unserved_question([], served_ids=[]) is None


# --- T052: mastery-pass detection within a category-mode session ---

QUESTION_CATEGORIES = {"q1": "airway", "q2": "airway", "q3": "pharmacology"}


def test_full_pass_not_complete_until_every_question_in_category_served():
    assert not full_pass_complete_for_category(QUESTION_CATEGORIES, "airway", served_ids=["q1"])
    assert full_pass_complete_for_category(QUESTION_CATEGORIES, "airway", served_ids=["q1", "q2"])


def test_full_pass_complete_ignores_other_categories():
    # pharmacology's q3 being unserved shouldn't block airway's pass completion
    assert full_pass_complete_for_category(QUESTION_CATEGORIES, "airway", served_ids=["q1", "q2"])


def test_full_pass_complete_false_for_unknown_category():
    assert not full_pass_complete_for_category(QUESTION_CATEGORIES, "monitoring", served_ids=["q1", "q2", "q3"])


def test_pass_was_perfect_true_when_all_answers_in_category_correct():
    answers = [
        {"question_id": "q1", "is_correct": True},
        {"question_id": "q2", "is_correct": True},
        {"question_id": "q3", "is_correct": False},  # different category, shouldn't matter
    ]
    assert pass_was_perfect_for_category(QUESTION_CATEGORIES, "airway", answers)


def test_pass_was_perfect_false_on_any_miss_in_category():
    answers = [
        {"question_id": "q1", "is_correct": True},
        {"question_id": "q2", "is_correct": False},
    ]
    assert not pass_was_perfect_for_category(QUESTION_CATEGORIES, "airway", answers)


def test_pass_was_perfect_false_when_no_answers_for_category():
    assert not pass_was_perfect_for_category(QUESTION_CATEGORIES, "airway", answers=[])


def test_correct_count_counts_only_correct_answers_in_category():
    # a real-world (non-perfect) pass should still count its correct answers -
    # this is what drives the stats page's accuracy display, independent of
    # the mastery streak (which pass_was_perfect_for_category gates separately)
    answers = [
        {"question_id": "q1", "is_correct": True},
        {"question_id": "q2", "is_correct": False},
        {"question_id": "q3", "is_correct": False},  # different category, shouldn't count
    ]
    assert correct_count_for_category(QUESTION_CATEGORIES, "airway", answers) == 1


def test_correct_count_zero_when_no_answers_for_category():
    assert correct_count_for_category(QUESTION_CATEGORIES, "airway", answers=[]) == 0
