"""Admin-only review queue. Only the private worker makes paid model calls."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select, text

from app.auth import require_admin
from app.db import get_db
from app.evaluation.fixer import _find_source_text
from app.evaluation.review import digest
from app.models.orm import Question, TaxonomyCategory
from app.presentations import citation_for

router = APIRouter(prefix="/admin/reviews", tags=["admin"])


class Action(BaseModel):
    version: int
    action: Literal["verify", "correct", "categorize"]
    topic_id: UUID | None = None


async def worker_recent(db):
    return bool(await db.scalar(text("SELECT last_seen > now()-interval '2 minutes' FROM review_worker")))


@router.get("")
async def queue(
    state: Literal["held", "pending", "passed", "all", "requests"] = "held",
    topic: UUID | None = None,
    search: str = Query("", max_length=120),
    offset: int = Query(0, ge=0),
    db=Depends(get_db),
    admin=Depends(require_admin),
):
    rows = await db.execute(
        text("""
        SELECT q.id,q.version,q.stem,q.status,q.review_state,t.name topic,r.state request,
          count(*) over() AS total
        FROM question q JOIN taxonomy_category t ON t.id=q.taxonomy_category_id
        LEFT JOIN LATERAL (
          SELECT state,created_at FROM review_request WHERE question_id=q.id
          ORDER BY created_at DESC LIMIT 1
        ) r ON true
        WHERE (:state='all' OR q.review_state=:state OR (:state='pending' AND q.review_state='legacy')
          OR (:state='requests' AND r.state IS NOT NULL))
          AND (CAST(:topic AS uuid) IS NULL OR t.id=:topic)
          AND (strpos(lower(q.stem),lower(:search))>0 OR q.id::text LIKE :search || '%')
        ORDER BY r.created_at DESC NULLS LAST, q.review_state='held' DESC,t.name,q.id
        LIMIT 20 OFFSET :offset
    """),
        dict(state=state, topic=topic, search=search.strip(), offset=offset),
    )
    items = [dict(r) for r in rows.mappings()]
    return {
        "items": items,
        "total": items[0]["total"] if items else 0,
        "worker_recent": await worker_recent(db),
    }


async def restrictions(db, q):
    return (
        await db.execute(
            text("""
      SELECT EXISTS(SELECT 1 FROM dispute WHERE question_id=:qid AND status='open') disputed,
      EXISTS(SELECT 1 FROM invalid_revision WHERE question_id=:qid AND version=:v) invalid,
      EXISTS(SELECT 1 FROM question_evaluation WHERE question_id=:qid AND question_version=:v
         AND decision='held' AND NOT is_administrative AND passage_hash IS NOT NULL
         AND repair_attempts<2) repairable
    """),
            {"qid": q.id, "v": q.version},
        )
    ).one()


async def permitted(db, q):
    flags = await restrictions(db, q)
    if q.status == "excluded" or flags.disputed:
        return []
    actions = []
    if not flags.invalid:
        actions.append("categorize")
        if q.review_state != "passed":
            actions.append("verify")
    if flags.repairable and q.review_state == "held":
        actions.append("correct")
    return actions


@router.get("/{qid}")
async def detail(qid: UUID, version: int | None = None, db=Depends(get_db), admin=Depends(require_admin)):
    q = await db.get(Question, qid)
    if not q:
        raise HTTPException(404, "Question not found")
    versions = (
        (
            await db.execute(
                text("""
        SELECT r.version,r.captured_at,t.name topic,e.decision,e.quality_score,
          i.reason invalid_reason,i.invalidated_at,
          (SELECT count(DISTINCT a.attempt_id) FROM quiz_answer a
             WHERE a.question_id=r.question_id AND a.version=r.version AND i.version IS NOT NULL) adjustments
        FROM question_revision r
        JOIN taxonomy_category t ON t.id=(r.snapshot->>'taxonomy_category_id')::uuid
        LEFT JOIN question_evaluation e ON e.question_id=r.question_id AND e.question_version=r.version AND e.decision IS NOT NULL
        LEFT JOIN invalid_revision i ON i.question_id=r.question_id AND i.version=r.version
        WHERE r.question_id=:qid ORDER BY r.version DESC
    """),
                {"qid": qid},
            )
        )
        .mappings()
        .all()
    )
    params = {"qid": qid, "v": q.version if version is None else version}
    row = (
        (
            await db.execute(
                text("""
        SELECT r.snapshot,e.model_name,e.prompt_template_id,e.reasoning,e.created_at reviewed_at,
          e.source_support,e.passage_hash,e.has_incorrect_answer,e.poorly_written,e.too_easy,e.is_administrative,
          e.repair_attempts,b.excerpt,b.reviewer_reason,b.matched
        FROM question_revision r
        LEFT JOIN question_evaluation e ON e.question_id=r.question_id AND e.question_version=r.version AND e.decision IS NOT NULL
        LEFT JOIN review_evidence b ON b.evaluation_id=e.id
        WHERE r.question_id=:qid AND r.version=:v
    """),
                params,
            )
        )
        .mappings()
        .one_or_none()
    )
    if not row:
        raise HTTPException(404, "Version not found")
    current = params["v"] == q.version
    snap = row.snapshot
    allowed = await db.scalar(
        text("SELECT approved FROM presentation_access WHERE user_id=:uid"), {"uid": UUID(admin)}
    )
    passage = await _find_source_text(db, snap["citation"]) if allowed else None
    source_changed = bool(row.passage_hash and passage and digest(passage) != row.passage_hash)
    citation = await citation_for(db, snap["citation"], admin, qid if current else None)
    if source_changed or (not current and not row.passage_hash):
        passage = None
        for key in ("local_revision", "viewer", "guide_question"):
            citation.pop(key, None)
    events = (
        (
            await db.execute(
                text("""
        SELECT action,version,state,created_at,result_version,updated_at FROM review_request
        WHERE question_id=:qid ORDER BY created_at DESC LIMIT 20
    """),
                {"qid": qid},
            )
        )
        .mappings()
        .all()
    )
    assessment = {
        k: v for k, v in row.items() if k not in ("snapshot", "passage_hash", "excerpt", "reviewer_reason")
    }
    if allowed and passage:
        assessment.update(excerpt=row.excerpt, reviewer_reason=row.reviewer_reason)
    return dict(
        id=q.id,
        current_version=q.version,
        version=params["v"],
        status=q.status,
        review_state=q.review_state,
        versions=[dict(x) for x in versions],
        requests=[dict(x) for x in events],
        worker_recent=await worker_recent(db),
        topic_id=snap["taxonomy_category_id"],
        stem=snap["stem"],
        options=snap["options"],
        explanation=snap["explanation"],
        citation=citation,
        passage=passage,
        access=bool(allowed),
        source_changed=source_changed,
        review=assessment,
        actions=await permitted(db, q) if current else [],
    )


@router.post("/{qid}", status_code=201)
async def request_action(qid: UUID, body: Action, db=Depends(get_db), admin=Depends(require_admin)):
    q = await db.scalar(
        select(Question).where(Question.id == qid).with_for_update().execution_options(populate_existing=True)
    )
    if not q:
        raise HTTPException(404, "Question not found")
    if q.version != body.version or body.action not in await permitted(db, q):
        raise HTTPException(409, "This version is no longer eligible for that action. Refresh the question.")
    await db.execute(
        text("""
        UPDATE review_request SET state='failed',updated_at=now() WHERE question_id=:qid
        AND state='running' AND updated_at < now()-interval '15 minutes'
    """),
        {"qid": qid},
    )
    if await db.scalar(
        text("SELECT 1 FROM review_request WHERE question_id=:qid AND state IN ('queued','running')"),
        {"qid": qid},
    ):
        raise HTTPException(409, "A request is already waiting or running.")
    moved = body.action == "categorize"
    if moved:
        topic = await db.get(TaxonomyCategory, body.topic_id) if body.topic_id else None
        if not topic or not topic.parent_id or topic.id == q.taxonomy_category_id:
            raise HTTPException(422, "Choose a different subcategory.")
        q.taxonomy_category_id = topic.id
        await db.flush()
        await db.refresh(q)
    await db.execute(
        text("""
      INSERT INTO review_request(question_id,version,requested_by,action,state,result_version)
      VALUES (:qid,:v,:uid,:action,:state,:rv)
    """),
        dict(
            qid=qid,
            v=body.version,
            uid=UUID(admin),
            action=body.action,
            state="moved" if moved else "queued",
            rv=q.version if moved else None,
        ),
    )
    await db.commit()
    return {"state": "moved" if moved else "queued", "version": q.version}
