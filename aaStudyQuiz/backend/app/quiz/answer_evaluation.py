"""
Answer evaluation (T043). Pure function over a Question row (or anything
with the same shape) - no DB access here, so it's fully unit-testable.
"""
from dataclasses import dataclass
from typing import Any


@dataclass
class AnswerResult:
    is_correct: bool
    correct_option_id: str
    explanation: str
    citation: dict
    status: str  # 'warned' or 'confirmed' - the Constitution III disclaimer flag


def evaluate_answer(question: Any, answer_option_id: str) -> AnswerResult:
    correct_option = next((opt for opt in question.options if opt["is_correct"]), None)
    if correct_option is None:
        raise ValueError("question has no option marked correct - data integrity issue")

    if not any(opt["id"] == answer_option_id for opt in question.options):
        raise ValueError(f"'{answer_option_id}' is not a valid option id for this question")

    return AnswerResult(
        is_correct=(answer_option_id == correct_option["id"]),
        correct_option_id=correct_option["id"],
        explanation=question.explanation,
        citation=question.citation,
        status=question.status,
    )
