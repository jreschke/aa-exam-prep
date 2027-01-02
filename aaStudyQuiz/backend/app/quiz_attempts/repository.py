"""Per-learner attempts, original submissions and version-specific adjustments."""

import json
import uuid

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.mastery.repository import lock_progress, rebuild_topic
from app.models.orm import QuizAttempt, utc_now


async def record_attempt(
    db: AsyncSession,
    *,
    user_id: str,
    mode: str,
    category_ids: list[uuid.UUID],
    category_label: str,
    total_questions: int,
    correct_count: int,
) -> QuizAttempt:
    attempt = QuizAttempt(
        user_id=uuid.UUID(user_id),
        mode=mode,
        category_ids=category_ids,
        category_label=category_label,
        total_questions=total_questions,
        correct_count=correct_count,
        completed_at=utc_now(),
    )
    db.add(attempt)
    await db.commit()
    await db.refresh(attempt)
    return attempt


async def list_recent_for_user(db: AsyncSession, user_id: str, limit: int = 20) -> list[QuizAttempt]:
    stmt = (
        select(QuizAttempt)
        .where(QuizAttempt.user_id == uuid.UUID(user_id), QuizAttempt.completed_at.is_not(None))
        .execution_options(populate_existing=True)
        .order_by(QuizAttempt.completed_at.desc())
        .limit(limit)
    )
    result = await db.execute(stmt)
    return list(result.scalars().all())


def build_category_label(category_ids: list[str], names_by_id: dict[str, str]) -> str:
    if not category_ids:
        return "Comprehensive quiz"
    names = [names_by_id.get(cid, "Unknown category") for cid in category_ids]
    if len(names) == 1:
        return names[0]
    return f"{names[0]} + {len(names) - 1} more"


async def score_attempt(db, attempt_id, *, complete=False):
    await db.execute(
        text("""
        UPDATE quiz_attempt t SET
          original_total=s.n, original_correct=s.hits, total_questions=s.valid,correct_count=s.correct,
          adjusted_at=s.adjusted, completed_at=CASE WHEN :complete THEN clock_timestamp() ELSE t.completed_at END
        FROM (SELECT count(*) n,count(*) FILTER(WHERE a.original_correct) hits,
          count(*) FILTER(WHERE i.version IS NULL) valid,
          count(*) FILTER(WHERE i.version IS NULL AND a.original_correct) correct,
          max(i.invalidated_at) adjusted
          FROM quiz_answer a LEFT JOIN invalid_revision i USING(question_id,version)
          WHERE a.attempt_id=:id) s WHERE t.id=:id
    """),
        {"id": attempt_id, "complete": complete},
    )

    # A shortened category quiz may become a full pass if every missing
    # original item was invalidated. A pending review alone never qualifies.
    if complete:
        await shortened_passes(db, attempt_id)


async def shortened_passes(db, attempt_id):
    rows = await db.execute(
        text("""
        WITH boundaries AS (
            SELECT sub_category_id,max(id) AS last_id FROM quiz_answer
            WHERE attempt_id=:id GROUP BY sub_category_id HAVING NOT bool_or(full_pass)
        )
        UPDATE quiz_answer a SET full_pass=true
        FROM boundaries b,quiz_attempt t
        WHERE t.id=:id AND t.mode='category' AND t.completed_at IS NOT NULL
          AND a.id=b.last_id AND NOT EXISTS (
            SELECT 1 FROM jsonb_each(t.original_pool) p
            WHERE p.value->>'topic'=b.sub_category_id::text
              AND NOT EXISTS (SELECT 1 FROM quiz_answer seen WHERE seen.attempt_id=t.id
                              AND seen.question_id=p.key::uuid)
              AND NOT EXISTS (SELECT 1 FROM invalid_revision i WHERE i.question_id=p.key::uuid
                              AND i.version=(p.value->>'version')::int)
          )
        RETURNING t.user_id,a.sub_category_id
    """),
        {"id": attempt_id},
    )
    for uid, topic in rows:
        await rebuild_topic(db, uid, topic)


async def save_answer(db, state, question, selected, correct, citation, full_pass):
    attempt_id = uuid.UUID(state["session_id"])
    await db.execute(
        text("""
        INSERT INTO quiz_answer(attempt_id, position,question_id,version,sub_category_id,
            option_order,selected,original_correct,citation,full_pass)
        VALUES (:aid,:pos,:qid,:version,:topic,:opts,:selected,:correct,CAST(:citation AS jsonb),:full)
    """),
        {
            "aid": attempt_id,
            "pos": len(state["answers"]),
            "qid": question.id,
            "version": question.version,
            "topic": question.taxonomy_category_id,
            "opts": [o["id"] for o in state["current"]["options"]],
            "selected": selected,
            "correct": correct,
            "citation": json.dumps(
                {k: v for k, v in citation.items() if k not in ("viewer", "local_revision", "guide_question")}
            ),
            "full": full_pass,
        },
    )
    await rebuild_topic(db, state["user_id"], question.taxonomy_category_id)


async def invalidate_revision(db, question_id, version, reason):
    """Caller owns the question lock and commits the decision and adjustment together."""
    key = {"qid": question_id, "v": version}
    inserted = await db.scalar(
        text("""
        INSERT INTO invalid_revision(question_id,version,reason) VALUES (:qid,:v,:reason)
        ON CONFLICT DO NOTHING RETURNING true
    """),
        {**key, "reason": reason},
    )
    if not inserted:
        return
    affected = await db.execute(
        text("""
        SELECT t.user_id,a.attempt_id,a.sub_category_id FROM quiz_answer a
        JOIN quiz_attempt t ON t.id=a.attempt_id WHERE a.question_id=:qid AND a.version=:v
        UNION ALL
        SELECT t.user_id,t.id,NULL::uuid FROM quiz_attempt t
        WHERE t.completed_at IS NOT NULL AND t.mode='category'
          AND t.original_pool ? CAST(CAST(:qid AS uuid) AS text)
          AND (t.original_pool->CAST(CAST(:qid AS uuid) AS text)->>'version')::int=:v
          AND NOT EXISTS (SELECT 1 FROM quiz_answer a WHERE a.attempt_id=t.id AND a.question_id=:qid)
        ORDER BY 1
    """),
        key,
    )
    topics = set()
    for uid, aid, topic in affected:
        await lock_progress(db, uid)
        if topic is None:
            await shortened_passes(db, aid)
            continue
        await score_attempt(db, aid)
        topics.add((uid, topic))
    for uid, topic in topics:
        if await db.scalar(
            text("SELECT 1 FROM mastery_record WHERE user_id=:u AND sub_category_id=:t"),
            {"u": uid, "t": topic},
        ):
            await rebuild_topic(db, uid, topic)


async def history(db, user_id, offset, limit):
    # Never include unserved options, pending questions or internal generation metadata.
    stmt = text("""
        WITH page AS (
          SELECT id,mode,category_label,started_at,completed_at,total_questions,correct_count,
                 original_total,original_correct,adjusted_at,category_ids
          FROM quiz_attempt WHERE user_id=:uid
          ORDER BY coalesce(started_at,completed_at) DESC,id LIMIT :lim OFFSET :off
        )
        SELECT p.*,coalesce(items.answers,'[]'::jsonb) answers FROM page p
        CROSS JOIN LATERAL (
          SELECT jsonb_agg(jsonb_build_object(
             'position',a.position,'question_id',a.question_id,'version',a.version,
             'topic',c.name,'topic_id',a.sub_category_id,'answered_at',a.answered_at,
             'selected',a.selected,'original_correct',a.original_correct,'citation',a.citation ||
             CASE WHEN allowed.approved AND sr.is_active AND sr.license_status='cleared' AND q.version=a.version
               THEN CASE WHEN a.citation->>'matched'='true' AND f.sha256 IS NOT NULL
                    THEN jsonb_build_object('local_revision',f.sha256)
                    WHEN sr.resource_type='study_guide' AND NOT (a.citation ? 'page')
                    THEN jsonb_build_object('guide_question',a.question_id)
                    ELSE '{}'::jsonb END
               ELSE '{}'::jsonb END,
             'reason',i.reason,'invalidated_at',i.invalidated_at,
             'stem',r.snapshot->>'stem','explanation',r.snapshot->>'explanation',
             'options',(SELECT jsonb_agg(opt ORDER BY array_position(a.option_order,opt->>'id'))
                        FROM jsonb_array_elements(r.snapshot->'options') opt)
          ) ORDER BY a.position) answers
          FROM quiz_answer a JOIN question_revision r USING(question_id,version)
          LEFT JOIN invalid_revision i USING(question_id,version)
          JOIN taxonomy_category c ON c.id=a.sub_category_id
          JOIN question q ON q.id=a.question_id
          LEFT JOIN presentation_access allowed ON allowed.user_id=:uid
          LEFT JOIN source_resource sr ON sr.id::text=a.citation->>'source_resource_id'
          LEFT JOIN presentation_file f ON f.source_id=sr.id AND f.version=sr.ingestion_version
          WHERE a.attempt_id=p.id
        ) items ORDER BY coalesce(p.started_at,p.completed_at) DESC,p.id
    """)
    return (await db.execute(stmt, {"uid": uuid.UUID(user_id), "lim": limit, "off": offset})).mappings().all()
