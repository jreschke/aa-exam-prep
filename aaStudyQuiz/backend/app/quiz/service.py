"""One transaction covers a submission, its score, topic progress and recovery state."""

import random
import uuid

from fastapi import HTTPException
from sqlalchemy import text

from app.mastery.repository import lock_progress
from app.presentations import citation_for
from app.quiz.answer_evaluation import evaluate_answer
from app.quiz.repository import get_question
from app.quiz.sampler_category import full_pass_complete_for_category, next_unserved_question
from app.quiz.session_store import add_answer, get_session, save_session
from app.quiz_attempts.repository import save_answer, score_attempt


def display(question):
    options = [{"id": o["id"], "text": o["text"]} for o in question.options]
    random.shuffle(options)
    return dict(id=str(question.id), stem=question.stem, options=options, status=question.status)


def withdraw(order, reserves, qid):
    order.remove(qid)
    if reserves:
        order.append(reserves.pop())


async def next_available(db, order, served, reserves):
    while (qid := next_unserved_question(order, served)) is not None:
        row = await get_question(db, uuid.UUID(qid))
        if row is not None:
            return row
        withdraw(order, reserves, qid)
    return None


async def owned_state(store, sid, uid):
    state = await get_session(store, sid)
    if not state or state["user_id"] != uid:
        raise HTTPException(404, "No active session with that id")
    if "current" not in state:
        raise HTTPException(409, "This quiz predates answer history. Please start a new quiz.")
    return state


async def grade(db, store, sid, uid, body):
    # PostgresSessions.get locks this session until save_session commits.
    state = await owned_state(store, sid, uid)
    qid = str(body.question_id)
    selected = body.answer_option_id
    last = state.get("feedback")
    if last and last["question"]["id"] == qid:
        if last["selected"] != selected:
            raise HTTPException(409, "A different answer was already recorded")
        return last["result"]
    order, served, reserves = state["pass_order"], state["questions_served"], state["reserves"]
    if qid != next_unserved_question(order, served):
        raise HTTPException(409, "Answer the current question first")
    question = await get_question(db, body.question_id)
    skipped = question is None or question.version != state.get("current_version")
    if skipped:
        withdraw(order, reserves, qid)
    else:
        try:
            result = evaluate_answer(question, selected)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        citation = await citation_for(db, result.citation, uid, question.id)
        add_answer(state, qid, selected, is_correct=result.is_correct)
        state["answers"][-1]["version"] = question.version
    following = await next_available(db, order, served, reserves)
    if state["answers"]:
        await lock_progress(db, uid)
        if not skipped:
            topics = state["question_categories"]
            full = state["mode"] == "category" and full_pass_complete_for_category(
                topics, str(question.taxonomy_category_id), served
            )
            await save_answer(db, state, question, selected, result.is_correct, citation, full)
        await score_attempt(db, uuid.UUID(sid), complete=following is None)
    upcoming = display(following) if following else None
    response = dict(
        skipped=skipped,
        total_questions=len(order),
        is_correct=None if skipped else result.is_correct,
        correct_option_id="" if skipped else result.correct_option_id,
        explanation="" if skipped else result.explanation,
        citation={} if skipped else citation,
        status="withdrawn" if skipped else result.status,
        next_question=upcoming,
        session_complete=following is None,
    )
    state["feedback"] = dict(question=state["current"], selected=selected, result=response)
    state["current"] = upcoming
    state["current_version"] = following.version if following else None
    await save_session(store, state)
    return response


async def restore(db, store, sid, uid):
    state = await owned_state(store, sid, uid)
    current = state["current"]
    feedback = state.get("feedback")
    notice = None
    changed = False
    if current:
        row = await get_question(db, uuid.UUID(current["id"]))
        if row is None or row.version != state["current_version"]:
            order, reserves = state["pass_order"], state["reserves"]
            withdraw(order, reserves, current["id"])
            following = await next_available(db, order, state["questions_served"], reserves)
            current = display(following) if following else None
            state.update(current=current, current_version=following.version if following else None)
            notice = "A question changed while you were away. It won’t count toward your score."
            if feedback:
                feedback["result"].update(
                    next_question=current, session_complete=current is None, total_questions=len(order)
                )
            if following is None and state["answers"]:
                await lock_progress(db, uid)
                await score_attempt(db, uuid.UUID(sid), complete=True)
            changed = True
    if feedback and not feedback["result"]["skipped"]:
        previous = feedback["question"]["id"]
        prior = await db.execute(
            text("""
            SELECT i.reason,q.version=a.version AS unchanged,
              EXISTS(SELECT 1 FROM presentation_access WHERE user_id=t.user_id AND approved) AS allowed
            FROM quiz_answer a JOIN quiz_attempt t ON t.id=a.attempt_id
            LEFT JOIN invalid_revision i USING(question_id,version)
            JOIN question q ON q.id=a.question_id
            WHERE t.id=:aid AND t.user_id=:uid AND a.question_id=:qid
        """),
            {"aid": uuid.UUID(sid), "uid": uuid.UUID(uid), "qid": uuid.UUID(previous)},
        )
        row = prior.one()
        if row.reason:
            feedback["result"].update(
                skipped=True, is_correct=None, explanation="", citation={}, correct_option_id=""
            )
            feedback["counted"] = True
            notice = "The previous answer was removed from scoring. See Stats for the adjustment."
            changed = True
        elif not row.unchanged or not row.allowed:
            for key in ("viewer", "local_revision", "guide_question"):
                feedback["result"]["citation"].pop(key, None)
    if changed:
        await save_session(store, state)
    return dict(
        sessionId=sid,
        mode=state["mode"],
        totalQuestions=len(state["pass_order"]),
        answeredCount=len(state["answers"]),
        currentQuestion=current,
        sessionComplete=current is None,
        feedback=feedback,
        notice=notice,
    )
