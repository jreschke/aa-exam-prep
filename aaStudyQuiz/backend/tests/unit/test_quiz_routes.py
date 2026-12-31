"""
_to_question_out shuffles option display order per-fetch, since the LLM
reliably puts the correct option first in storage - without this, the
first option is always correct, which defeats the point of a multiple-
choice question. Options carry their own "id" (not array position), so
this is a pure display concern.
"""
import uuid
from types import SimpleNamespace

from app.quiz.routes import _to_question_out


def _fake_question(option_count: int = 4):
    return SimpleNamespace(
        id=uuid.uuid4(),
        stem="Sample stem?",
        status="warned",
        options=[
            {"id": chr(ord("a") + i), "text": f"Option {i}", "is_correct": i == 0} for i in range(option_count)
        ],
    )


def test_option_order_is_not_always_the_same():
    question = _fake_question()
    orderings = {tuple(o["id"] for o in _to_question_out(question).options) for _ in range(30)}

    # With 4 options there are 24 possible orderings - landing on exactly
    # one across 30 independent shuffles is astronomically unlikely unless
    # shuffling isn't actually happening.
    assert len(orderings) > 1


def test_shuffling_preserves_the_full_option_set():
    question = _fake_question()
    original_ids = {o["id"] for o in question.options}

    for _ in range(10):
        out = _to_question_out(question)
        assert {o["id"] for o in out.options} == original_ids
        assert len(out.options) == len(question.options)


def test_is_correct_never_reaches_the_output():
    question = _fake_question()
    out = _to_question_out(question)
    for option in out.options:
        assert "is_correct" not in option
