"""
scripts/run_fix.py must never leave a known-wrong answer in front of students,
must not re-edit a question it already fixed, and must not revive a question
someone excluded for another reason.
"""
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.evaluation.fixer import FixResult
from scripts import run_fix


@pytest.fixture(autouse=True)
def mock_db_claims(monkeypatch):
    monkeypatch.setattr(run_fix, "claim_repair", AsyncMock(return_value=True))
    monkeypatch.setattr(run_fix, "current_revision", AsyncMock(return_value=True))


def _question(status="warned", metadata=None):
    return SimpleNamespace(
        id=uuid.uuid4(),
        status=status,
        review_state="held",
        stem="old stem",
        options=[],
        explanation="old",
        citation={"source_resource_id": "r", "locator": "page 12", "primekg_node_ids": []},
        taxonomy_category_id=uuid.uuid4(),
        is_all_none_of_above=False,
        version=1,
        generation_metadata=metadata or {"model": "m", "model_version": "m", "prompt_template_id": "t"},
    )


def _evaluation(has_incorrect_answer=True):
    return SimpleNamespace(has_incorrect_answer=has_incorrect_answer)


class FakeDB:
    def __init__(self, rows):
        self.rows = rows

    async def execute(self, stmt):
        return SimpleNamespace(all=lambda: self.rows)

    async def get(self, model, key):
        return SimpleNamespace(name="Pharmacology")

    async def commit(self):
        pass


GOOD_FIX = FixResult(
    stem="new stem",
    options=[{"id": x, "text": x, "is_correct": x == "a"} for x in "abcd"],
    explanation="new",
    is_all_none_of_above=False,
    model="claude",
    prompt_template_id="mcq-fix-v2",
)


@pytest.mark.parametrize("failure", [AsyncMock(return_value=None), AsyncMock(side_effect=RuntimeError("api down"))])
async def test_failed_fix_of_a_wrong_answer_takes_the_question_out_of_the_quiz(monkeypatch, failure):
    monkeypatch.setattr(run_fix, "fix_question", failure)
    question = _question()
    await run_fix.run_fixes(FakeDB([(question, _evaluation())]), None)
    assert question.review_state == "held"


async def test_failed_fix_of_a_style_problem_stays_held(monkeypatch):
    monkeypatch.setattr(run_fix, "fix_question", AsyncMock(return_value=None))
    question = _question()
    await run_fix.run_fixes(FakeDB([(question, _evaluation(has_incorrect_answer=False))]), None)
    assert question.review_state == "held"


async def test_invalid_fix_of_a_wrong_answer_takes_the_question_out_of_the_quiz(monkeypatch):
    bad_fix = FixResult(**{**GOOD_FIX.__dict__, "options": [{"id": "a", "text": "a", "is_correct": True}]})
    monkeypatch.setattr(run_fix, "fix_question", AsyncMock(return_value=bad_fix))
    question = _question()
    await run_fix.run_fixes(FakeDB([(question, _evaluation())]), None)
    assert question.review_state == "held"


async def test_successful_retry_needs_fresh_approval(monkeypatch):
    monkeypatch.setattr(run_fix, "fix_question", AsyncMock(return_value=GOOD_FIX))
    question = _question()
    await run_fix.run_fixes(FakeDB([(question, _evaluation())]), None)
    assert question.review_state == "pending"
    assert question.stem == "new stem"


async def test_citation_stays_on_the_real_page(monkeypatch):
    monkeypatch.setattr(run_fix, "fix_question", AsyncMock(return_value=GOOD_FIX))
    question = _question()
    await run_fix.run_fixes(FakeDB([(question, _evaluation())]), None)
    assert question.citation["locator"] == "page 12"


async def test_running_again_does_not_re_edit_a_fixed_question(monkeypatch):
    fix = AsyncMock(return_value=GOOD_FIX)
    monkeypatch.setattr(run_fix, "fix_question", fix)
    question = _question()
    db = FakeDB([(question, _evaluation())])
    await run_fix.run_fixes(db, None)
    await run_fix.run_fixes(db, None)
    assert fix.await_count == 1
    assert question.version == 2


async def test_question_excluded_for_another_reason_is_left_alone(monkeypatch):
    fix = AsyncMock(return_value=GOOD_FIX)
    monkeypatch.setattr(run_fix, "fix_question", fix)
    question = _question(status="excluded")
    await run_fix.run_fixes(FakeDB([(question, _evaluation())]), None)
    fix.assert_not_awaited()
    assert question.status == "excluded"


async def test_question_judged_twice_is_fixed_once(monkeypatch):
    fix = AsyncMock(return_value=GOOD_FIX)
    monkeypatch.setattr(run_fix, "fix_question", fix)
    question = _question()
    await run_fix.run_fixes(FakeDB([(question, _evaluation()), (question, _evaluation())]), None)
    assert fix.await_count == 1


async def test_limit_counts_questions_still_needing_a_fix(monkeypatch):
    fix = AsyncMock(return_value=GOOD_FIX)
    monkeypatch.setattr(run_fix, "fix_question", fix)
    already_fixed = _question(metadata={"fixed_by_model": "claude"})
    needs_fix = _question()
    await run_fix.run_fixes(FakeDB([(already_fixed, _evaluation()), (needs_fix, _evaluation())]), 1)
    assert needs_fix.stem == "new stem"
