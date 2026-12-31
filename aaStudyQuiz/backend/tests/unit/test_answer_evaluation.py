"""
T043: answer-response payload. Correctness, the citation-linked
explanation, and the warned/confirmed disclaimer all come straight off the
stored Question row - this is a pure function over that data so it's
testable without a DB. (The "leading distractor" rationale mentioned in
Constitution V is folded into Question.explanation itself, generated at
authoring time per prompt_templates.py's rule 5, rather than a separate
field computed here - there's no per-user "most commonly chosen wrong
answer" stat tracked yet that a separate field could reflect.)
"""
from app.quiz.answer_evaluation import evaluate_answer


class _FakeQuestion:
    def __init__(self, options, explanation, citation, status):
        self.options = options
        self.explanation = explanation
        self.citation = citation
        self.status = status


def _sample_question(status="warned"):
    return _FakeQuestion(
        options=[
            {"id": "a", "text": "1.5-2.5 mg/kg IV", "is_correct": True},
            {"id": "b", "text": "5-10 mg/kg IV", "is_correct": False},
        ],
        explanation="Per the cited slide, induction dose is 1.5-2.5 mg/kg IV.",
        citation={"source_resource_id": "res-1", "locator": "slide 12"},
        status=status,
    )


def test_correct_answer_evaluated_correctly():
    result = evaluate_answer(_sample_question(), answer_option_id="a")
    assert result.is_correct is True
    assert result.correct_option_id == "a"


def test_incorrect_answer_evaluated_correctly():
    result = evaluate_answer(_sample_question(), answer_option_id="b")
    assert result.is_correct is False
    assert result.correct_option_id == "a"


def test_response_includes_explanation_and_citation():
    result = evaluate_answer(_sample_question(), answer_option_id="a")
    assert "1.5-2.5 mg/kg" in result.explanation
    assert result.citation["locator"] == "slide 12"


def test_warned_status_carried_through():
    result = evaluate_answer(_sample_question(status="warned"), answer_option_id="a")
    assert result.status == "warned"


def test_confirmed_status_carried_through():
    result = evaluate_answer(_sample_question(status="confirmed"), answer_option_id="a")
    assert result.status == "confirmed"


def test_invalid_option_id_raises():
    import pytest

    with pytest.raises(ValueError, match="not a valid option"):
        evaluate_answer(_sample_question(), answer_option_id="z")
