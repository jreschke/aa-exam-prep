"""Review one immutable revision. Never hold a database transaction across an API call."""

import hashlib

from sqlalchemy import select, text

from app.evaluation.fixer import _find_source_text
from app.evaluation.judge import judge_question, reviewer_model
from app.evaluation.prompt_templates import MCQ_JUDGE_TEMPLATE_ID
from app.models.orm import Question, QuestionEvaluation
from app.quiz_attempts.repository import invalidate_revision


def digest(passage):
    return hashlib.sha256(passage.encode()).hexdigest() if passage else None


def valid_choices(options):
    return (
        isinstance(options, list)
        and len(options) == 4
        and all(
            isinstance(o, dict)
            and isinstance(o.get("is_correct"), bool)
            and all(isinstance(o.get(k), str) and o[k].strip() for k in ("id", "text"))
            for o in options
        )
        and sum(o["is_correct"] for o in options) == 1
        and all(len({o[k].strip().casefold() for o in options}) == 4 for k in ("id", "text"))
    )


async def review_one(db, qid, version):
    question = await db.get(Question, qid, populate_existing=True)
    if not question or question.version != version or question.review_state not in ("legacy", "pending"):
        await db.commit()
        return "stale"
    passage = await _find_source_text(db, question.citation)
    await db.commit()
    result = assess(question, passage)
    current = await db.scalar(
        select(Question)
        .where(
            Question.id == qid,
            Question.version == version,
            Question.review_state.in_(["legacy", "pending"]),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if current is None or await _find_source_text(db, current.citation) != passage:
        await db.rollback()
        return "stale"

    decision = await save_decision(db, current, passage, *result)
    await db.commit()
    return decision


def assess(question, passage):
    fields = dict(
        model_name="source-check",
        source_support="missing",
        reasoning="Expected exactly one active cleared passage.",
    )
    verdict = None
    passed = False
    if passage and valid_choices(question.options):
        model = reviewer_model(question.generation_metadata)
        verdict = judge_question(question, passage, model)
        passed = verdict.passes(passage)
        fields = verdict.model_dump(exclude={"evidence"})
        fields["model_name"] = model
        if verdict.source_support == "supported" and not (
            verdict.evidence.strip() and verdict.evidence in passage
        ):
            fields.update(
                source_support="insufficient",
                reasoning="No matching evidence in the cited passage.",
            )
    elif passage:
        fields.update(
            source_support="invalid",
            reasoning="Invalid options or answer key.",
            has_incorrect_answer=True,
        )

    return passed, verdict, fields


async def save_decision(db, current, passage, passed, verdict, fields):
    qid, version = current.id, current.version
    decision = "passed" if passed else "held"
    evaluation = QuestionEvaluation(
        question_id=qid,
        question_version=version,
        source="model",
        prompt_template_id=MCQ_JUDGE_TEMPLATE_ID,
        passage_hash=digest(passage),
        decision=decision,
        **fields,
    )
    db.add(evaluation)
    await db.flush()
    if verdict:
        await db.execute(
            text("""
            INSERT INTO review_evidence(evaluation_id,excerpt,reviewer_reason,matched)
            VALUES (:id,:excerpt,:reason,:matched)
        """),
            dict(
                id=evaluation.id,
                excerpt=verdict.evidence,
                reason=verdict.reasoning,
                matched=bool(verdict.evidence.strip() and verdict.evidence in passage),
            ),
        )
    if (
        fields.get("has_incorrect_answer")
        or fields.get("is_administrative")
        or fields["source_support"] == "contradicted"
    ):
        await invalidate_revision(db, qid, version, "Source review found an invalid question or answer")
    current.review_state = decision
    return decision
