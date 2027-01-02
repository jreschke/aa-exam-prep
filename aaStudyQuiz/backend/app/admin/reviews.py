"""Admin-only review queue. Only the private worker makes paid model calls."""

import re
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, text

from app.auth import require_admin
from app.db import get_db
from app.evaluation.fixer import _find_source_text
from app.evaluation.review import digest
from app.models.orm import Question, TaxonomyCategory
from app.presentations import citation_for
from app.quiz_attempts.repository import invalidate_revision

router = APIRouter(prefix="/admin/reviews", tags=["admin"])


class Action(BaseModel):
    version: int
    action: Literal["verify", "correct", "categorize"]
    topic_id: UUID | None = None


async def worker_recent(db):
    return bool(await db.scalar(text("SELECT last_seen > now()-interval '2 minutes' FROM review_worker")))


@router.get("")
async def queue(
    state: Literal[
        "held",
        "pending",
        "passed",
        "all",
        "requests",
        "drafts",
        "flagged",
        "human",
        "deleted",
        "replace",
        "rewrite",
        "check",
        "routine",
    ] = "held",
    topic: UUID | None = None,
    search: str = Query("", max_length=120),
    offset: int = Query(0, ge=0),
    db=Depends(get_db),
    admin=Depends(require_admin),
    available: bool = False,
):
    rows = await db.execute(
        text("""
        SELECT q.id,q.version,q.stem,d.stem draft_stem,q.status,q.review_state,t.name topic,r.state request,a.priority,a.reasons,
          count(*) over() AS total
        FROM question q JOIN taxonomy_category t ON t.id=q.taxonomy_category_id
        LEFT JOIN replacement_draft d ON (d.question_id,d.version)=(q.id,q.version)
        LEFT JOIN exam_screen a ON (a.question_id,a.version)=(q.id,q.version)
        LEFT JOIN LATERAL (
          SELECT state,created_at FROM review_request WHERE question_id=q.id
          ORDER BY created_at DESC LIMIT 1
        ) r ON true
        WHERE (:state='all' OR q.review_state=:state OR (:state='pending' AND q.review_state='legacy')
          OR (:state='drafts' AND d.id IS NOT NULL) OR :state=a.priority OR (:state='flagged' AND (
            EXISTS(SELECT 1 FROM human_review h WHERE h.question_id=q.id AND h.version=q.version
              AND h.action='flag' AND h.actor=:uid)
            OR EXISTS(SELECT 1 FROM question_evaluation e WHERE e.question_id=q.id
              AND e.source='human' AND e.user_id=:uid AND (e.question_version=q.version
              OR (e.question_version IS NULL AND NOT EXISTS (SELECT 1 FROM human_review h
                 WHERE h.question_id=q.id AND h.action<>'flag' AND h.created_at>e.created_at)))
              AND (e.has_incorrect_answer OR e.is_administrative OR e.too_easy OR e.poorly_written))))
          OR (:state='requests' AND r.state IS NOT NULL))
          AND (NOT :available OR (q.status IN ('confirmed','warned')
            AND q.review_state IN ('legacy','passed','human')
            AND NOT EXISTS(SELECT 1 FROM dispute d WHERE d.question_id=q.id AND d.status='open'
                 AND (d.question_version=q.version OR d.question_version IS NULL))
            AND NOT EXISTS(SELECT 1 FROM invalid_revision i WHERE i.question_id=q.id AND i.version=q.version)))
          AND (CAST(:topic AS uuid) IS NULL OR t.id=:topic)
          AND (strpos(lower(q.stem),lower(:search))>0 OR strpos(lower(d.stem),lower(:search))>0 OR q.id::text LIKE :search || '%')
        ORDER BY q.status='excluded',r.created_at DESC NULLS LAST, q.review_state='held' DESC,t.name,q.id
        LIMIT 20 OFFSET :offset
    """),
        dict(
            state=state,
            uid=UUID(admin),
            available=available,
            topic=topic,
            search=search.strip(),
            offset=offset,
        ),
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
    if q.review_state in ("human", "deleted") or q.status == "excluded" or flags.disputed:
        return []
    actions = []
    if not flags.invalid:
        actions.append("categorize")
        if q.review_state != "passed":
            actions.append("verify")
    if flags.repairable and q.review_state == "held":
        actions.append("correct")
    return actions


async def replacement(db, q, admin):
    row = (
        (
            await db.execute(
                text("""
        SELECT * FROM replacement_draft WHERE question_id=:qid AND version=:v
    """),
                dict(qid=q.id, v=q.version),
            )
        )
        .mappings()
        .first()
    )
    if not row:
        return None
    ref = dict(source_resource_id=str(row.source_id), locator=row.locator, primekg_node_ids=[])
    citation = await citation_for(db, ref, admin)
    passage = None
    if citation.get("local_revision") == row.file_hash:
        passage = await _find_source_text(db, ref)
    ready = bool(passage and digest(passage) == row.passage_hash)
    return dict(
        id=row.id,
        stem=row.stem,
        explanation=row.explanation,
        options=[
            dict(id=o["id"], text=c, is_correct=i == row.correct)
            for i, (o, c) in enumerate(zip(q.options, row.choices))
        ],
        citation=citation,
        passage=passage if ready else None,
        ready=ready,
        ref=ref,
    )


@router.get("/{qid}")
async def detail(qid: UUID, version: int | None = None, db=Depends(get_db), admin=Depends(require_admin)):
    q = await db.get(Question, qid)
    if not q:
        raise HTTPException(404, "Question not found")
    versions = (
        (
            await db.execute(
                text("""
        SELECT r.version,r.captured_at,t.name topic,coalesce(h.action,e.decision) decision,h.reason human_reason,e.quality_score,
          i.reason invalid_reason,i.invalidated_at,
          (SELECT count(DISTINCT a.attempt_id) FROM quiz_answer a
             WHERE a.question_id=r.question_id AND a.version=r.version AND i.version IS NOT NULL) adjustments
        FROM question_revision r
        JOIN taxonomy_category t ON t.id=(r.snapshot->>'taxonomy_category_id')::uuid
        LEFT JOIN question_evaluation e ON e.question_id=r.question_id AND e.question_version=r.version AND e.decision IS NOT NULL
        LEFT JOIN human_review h ON h.question_id=r.question_id AND h.version=r.version AND h.action<>'flag'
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
    notes = (
        (
            await db.execute(
                text("""
        SELECT action,reason,created_at,CASE WHEN :allowed THEN source_text END source_text
        FROM human_review WHERE question_id=:qid AND version=:v ORDER BY created_at DESC
    """),
                {**params, "allowed": bool(allowed)},
            )
        )
        .mappings()
        .all()
    )
    screen = (
        (
            await db.execute(
                text("SELECT priority,reasons FROM exam_screen WHERE question_id=:qid AND version=:v"), params
            )
        )
        .mappings()
        .first()
    )
    flags = await restrictions(db, q)
    ratings = (
        (
            await db.execute(
                text("""
        SELECT DISTINCT is_administrative,has_incorrect_answer,poorly_written,too_easy
        FROM question_evaluation WHERE question_id=:qid AND source='human' AND user_id=:uid
        AND (question_version=:v OR (question_version IS NULL AND NOT EXISTS (
          SELECT 1 FROM human_review WHERE question_id=:qid AND version<=:v AND action<>'flag'
          AND created_at>question_evaluation.created_at)))
    """),
                {**params, "uid": UUID(admin)},
            )
        )
        .mappings()
        .all()
    )
    return dict(
        draft=await replacement(db, q, admin) if current else None,
        notes=[dict(n) for n in notes],
        ratings=[dict(n) for n in ratings],
        screen=dict(screen) if screen else None,
        disputed=flags.disputed,
        other_hold=q.status == "excluded"
        and ("admin_hold" not in q.generation_metadata or "citation_hold" in q.generation_metadata),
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


class HumanAction(BaseModel):
    draft_id: UUID | None = None
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    version: int
    action: Literal["human", "deleted", "flag"]
    reason: str = Field(min_length=1, max_length=1500)
    stem: str | None = Field(None, min_length=1, max_length=6000)
    choices: list[str] | None = None
    correct: int | None = None
    explanation: str | None = Field(None, min_length=1, max_length=10000)
    source_text: str | None = Field(None, min_length=1, max_length=30000)
    topic_id: UUID | None = None
    invalidate: bool = False


@router.post("/{qid}/human")
async def human_action(qid: UUID, body: HumanAction, db=Depends(get_db), admin=Depends(require_admin)):
    q = await db.scalar(
        select(Question).where(Question.id == qid).with_for_update().execution_options(populate_existing=True)
    )
    if not q:
        raise HTTPException(404, "Question not found")
    if q.version != body.version or q.review_state == "deleted":
        raise HTTPException(409, "Revision changed or archived. Refresh before continuing.")
    args = dict(qid=qid, v=q.version, uid=UUID(admin), action=body.action, reason=body.reason, source=None)
    if body.draft_id:
        draft = await replacement(db, q, admin)
        if body.action != "human" or not draft or draft["id"] != body.draft_id or not draft["ready"]:
            raise HTTPException(409, "Draft, source or presentation access changed. Refresh before approval.")
    flags = await restrictions(db, q)
    metadata = dict(q.generation_metadata)
    if body.action == "flag":
        if body.invalidate:
            raise HTTPException(422, "Flags cannot invalidate scores.")
        if q.status != "excluded":
            metadata["admin_hold"] = {"previous_status": q.status, "reason": body.reason}
            q.generation_metadata = metadata
            q.status = "excluded"
    else:
        if flags.disputed:
            raise HTTPException(409, "Resolve the dispute first.")
        if body.action == "human":
            if (
                not body.stem
                or not body.explanation
                or not body.choices
                or len(body.choices) != len(q.options)
                or body.correct not in range(len(q.options))
            ):
                raise HTTPException(422, "Provide a complete question and one correct answer.")
            choices = [c.strip() for c in body.choices]
            if any(not c or len(c) > 3000 for c in choices) or len({c.casefold() for c in choices}) != len(
                choices
            ):
                raise HTTPException(422, "Each answer must be distinct and nonblank.")
            if body.topic_id and body.topic_id != q.taxonomy_category_id:
                topic = await db.get(TaxonomyCategory, body.topic_id)
                if not topic or not topic.parent_id:
                    raise HTTPException(422, "Choose a subcategory.")
                q.taxonomy_category_id = topic.id
            if body.source_text:
                if not await db.scalar(
                    text("SELECT approved FROM presentation_access WHERE user_id=:uid"), args
                ):
                    raise HTTPException(403, "Presentation approval required.")
                args["source"] = body.source_text
            elif not body.draft_id:
                args["source"] = await db.scalar(
                    text(
                        "SELECT source_text FROM human_review WHERE question_id=:qid AND version=:v AND action='human'"
                    ),
                    args,
                )
            if body.draft_id:
                q.citation = draft["ref"]
                metadata["approved_draft"] = str(body.draft_id)
            # Preserve option ids for grading. Never accept an arbitrary citation or metadata.
            q.stem = body.stem
            q.explanation = body.explanation
            q.options = [
                dict(id=o["id"], text=choices[i], is_correct=i == body.correct)
                for i, o in enumerate(q.options)
            ]
            q.is_all_none_of_above = any(
                re.search(r"\b(all|none) of (the )?above\b", c, re.I) for c in choices
            )
        if body.invalidate and not flags.invalid:
            with db.no_autoflush:
                await invalidate_revision(db, qid, body.version, "Invalidated during human review")
        release = q.status != "excluded" or ("admin_hold" in metadata and "citation_hold" not in metadata)
        metadata.pop("admin_hold", None)
        q.generation_metadata = metadata
        q.version = body.version + 1
        await db.flush()
        await db.refresh(q)
        args["v"] = q.version
    await db.execute(
        text("""
        INSERT INTO human_review(question_id,version,actor,action,reason,source_text)
        VALUES(:qid,:v,:uid,:action,:reason,:source)
    """),
        args,
    )
    if body.action != "flag":
        q.review_state = body.action
        q.status = "confirmed" if release and body.action == "human" else "excluded"
    await db.execute(
        text("""
        UPDATE review_request SET state='stale',updated_at=now() WHERE question_id=:qid
          AND state IN ('queued','running')
    """),
        args,
    )
    await db.commit()
    return {"version": q.version, "status": q.status, "state": q.review_state}
