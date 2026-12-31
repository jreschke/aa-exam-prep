"""
T021 (Constitution IX / FR-014): a sub-category is mastered only after two
consecutive full passes through its question pool with zero incorrect
answers. Any incorrect answer resets progress toward mastery.
"""
from app.mastery.evaluator import MasteryState, evaluate_pass


def test_two_consecutive_perfect_passes_yields_mastery():
    state = MasteryState(consecutive_full_passes=0, mastery_status="unmastered")

    state = evaluate_pass(state, pass_was_perfect=True)
    assert state.consecutive_full_passes == 1
    assert state.mastery_status == "unmastered"

    state = evaluate_pass(state, pass_was_perfect=True)
    assert state.consecutive_full_passes == 2
    assert state.mastery_status == "mastered"


def test_single_perfect_pass_is_not_enough():
    state = MasteryState(consecutive_full_passes=0, mastery_status="unmastered")
    state = evaluate_pass(state, pass_was_perfect=True)
    assert state.mastery_status == "unmastered"


def test_any_miss_resets_progress():
    state = MasteryState(consecutive_full_passes=1, mastery_status="unmastered")
    state = evaluate_pass(state, pass_was_perfect=False)
    assert state.consecutive_full_passes == 0
    assert state.mastery_status == "unmastered"


def test_miss_after_mastery_resets_status():
    # Even an already-mastered category reverts if the user later misses one
    state = MasteryState(consecutive_full_passes=2, mastery_status="mastered")
    state = evaluate_pass(state, pass_was_perfect=False)
    assert state.consecutive_full_passes == 0
    assert state.mastery_status == "unmastered"
