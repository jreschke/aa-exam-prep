"""Text references for quiz takers. Explicit, revocable grants for the private PDFs."""

import hashlib
import re
from pathlib import Path
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, StrictBool
from sqlalchemy import text

from app.auth import get_current_user_id, require_admin
from app.config import settings
from app.db import get_db

router = APIRouter()


def display_title(name: str) -> str:
    name = re.split(r"[/\\]", name)[-1].strip()
    name = re.sub(r"\.(?:pdf|pptx?|docx?|md)$", "", name, flags=re.I)
    return re.sub(r"_[a-f0-9]{8}$", "", name, flags=re.I).strip()


def describe(citation, row):
    result = dict(citation)
    for key in (
        "title",
        "page",
        "page_count",
        "viewer",
        "local_revision",
        "matched",
        "guide_question",
    ):
        result.pop(key, None)
    if not row:
        return result
    result["title"] = display_title(row["name"])
    loc = citation.get("locator", "")
    match = re.fullmatch(r"page ([1-9]\d{0,5})(?:, part [1-9]\d*)?", loc)
    if match and row["chunk_text"]:
        page = int(match[1])
        result["page"] = page
        if (
            row["pages"]
            and page <= row["pages"]
            and row["passage_hash"] == hashlib.sha256(row["chunk_text"].encode()).hexdigest()
        ):
            result.update(matched=True, page_count=row["pages"])
            if row["allowed"] and row["active"]:
                result["local_revision"] = row["sha256"]
                if row["published"]:
                    result["viewer"] = row["sha256"]
    return result


async def citation_for(db, citation, user_id, question_id=None):
    try:
        sid = UUID(str(citation.get("source_resource_id")))
    except ValueError:
        return describe(citation, None)
    row = (
        (
            await db.execute(
                text("""
        SELECT s.resource_type, COALESCE(f.title,s.name) AS name, f.published, s.is_active AND s.license_status='cleared' AS active,
            f.pages,f.sha256,f.passages ->> CAST(:loc AS text) AS passage_hash,
            (SELECT min(c.chunk_text) FROM resource_chunk c WHERE c.source_resource_id=s.id
             AND c.locator=:loc HAVING COUNT(*)=1) AS chunk_text,
            EXISTS(SELECT 1 FROM presentation_access WHERE user_id=:uid AND approved) AS allowed
        FROM source_resource s LEFT JOIN presentation_file f ON f.source_id=s.id
          AND f.version=s.ingestion_version WHERE s.id=:sid
    """),
                dict(loc=citation.get("locator", ""), uid=UUID(user_id), sid=sid),
            )
        )
        .mappings()
        .first()
    )
    result = describe(citation, row)
    if (
        question_id
        and row
        and row["resource_type"] == "study_guide"
        and row["allowed"]
        and row["active"]
        and row["chunk_text"]
        and "page" not in result
    ):
        result["guide_question"] = str(question_id)
    return result


class Grant(BaseModel):
    approved: StrictBool


@router.get("/admin/presentation-access")
async def grants(db=Depends(get_db), admin=Depends(require_admin)):
    return (
        (
            await db.execute(
                text(
                    "SELECT user_id FROM presentation_access WHERE approved ORDER BY changed_at DESC"
                )
            )
        )
        .scalars()
        .all()
    )


@router.put("/admin/presentation-access/{uid}")
async def grant(uid: UUID, body: Grant, db=Depends(get_db), admin=Depends(require_admin)):
    params = dict(uid=uid, allow=body.approved, who=UUID(admin))
    await db.execute(
        text("""
        INSERT INTO presentation_access (user_id, approved, changed_by) VALUES (:uid,:allow,:who)
        ON CONFLICT (user_id) DO UPDATE SET approved=:allow,changed_by=:who,changed_at=now()
    """),
        params,
    )
    await db.execute(
        text("""
        INSERT INTO presentation_access_event (user_id,approved,changed_by) VALUES (:uid,:allow,:who)
    """),
        params,
    )
    await db.commit()
    return body


def storage_target(digest):
    if not (
        settings.supabase_url.startswith("https://")
        and settings.supabase_service_role_key
        and re.fullmatch(r"[A-Za-z0-9_-]+", settings.presentation_bucket)
    ):
        raise HTTPException(503, "Private storage unavailable")
    key = settings.supabase_service_role_key
    url = f"{settings.supabase_url.rstrip('/')}/storage/v1/object/{settings.presentation_bucket}/{digest}.pdf"
    return url, {"Authorization": f"Bearer {key}", "apikey": key}


async def read_pdf(digest):
    try:
        if settings.presentation_dir:
            import asyncio

            return await asyncio.to_thread(
                (Path(settings.presentation_dir) / f"{digest}.pdf").read_bytes
            )
        url, headers = storage_target(digest)
        async with httpx.AsyncClient(timeout=45) as client:
            resp = await client.get(url, headers=headers)
            resp.raise_for_status()
            return resp.content
    except (OSError, httpx.HTTPError):
        raise HTTPException(503, "Presentation unavailable") from None


async def check_access(db, user_id, sid, digest, *, hosted):
    if not re.fullmatch("[a-f0-9]{64}", digest):
        raise HTTPException(404, "Unknown revision")
    allowed = await db.scalar(
        text("""
        SELECT 1 FROM presentation_file f JOIN source_resource s
        ON f.source_id=s.id AND f.version=s.ingestion_version
        WHERE (NOT :hosted OR f.published) AND s.id=:sid AND f.sha256=:digest AND s.is_active AND s.license_status='cleared'
        AND EXISTS (SELECT 1 FROM presentation_access WHERE user_id=:uid AND approved)
    """),
        dict(sid=sid, digest=digest, uid=UUID(user_id), hosted=hosted),
    )
    if not allowed:
        raise HTTPException(403, "Presentation access required")


@router.post("/presentations/{sid}/{digest}/local-access")
async def local_access(
    sid: UUID, digest: str, db=Depends(get_db), user_id=Depends(get_current_user_id)
):
    """Authorize metadata-only revisions without serving any document bytes."""
    await check_access(db, user_id, sid, digest, hosted=False)
    return {"allowed": True}


@router.get("/presentations/{sid}/{digest}")
async def presentation(
    sid: UUID, digest: str, db=Depends(get_db), user_id=Depends(get_current_user_id)
):
    await check_access(db, user_id, sid, digest, hosted=True)
    data = await read_pdf(digest)
    if hashlib.sha256(data).hexdigest() != digest:
        raise HTTPException(503, "Presentation revision mismatch")
    return Response(
        data,
        media_type="application/pdf",
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": 'attachment; filename="presentation.pdf"',
        },
    )


@router.post("/presentations/guide/{question_id}/anchors")
async def guide_anchors(
    question_id: UUID, db=Depends(get_db), user_id=Depends(get_current_user_id)
):
    """Return short search terms for the cited passage in an approved local Word guide."""
    passage = await db.scalar(
        text("""
        SELECT min(c.chunk_text) FROM question q
        JOIN source_resource s ON s.id::text=q.citation->>'source_resource_id'
        JOIN resource_chunk c ON c.source_resource_id=s.id AND c.locator=q.citation->>'locator'
        WHERE q.id=:qid AND q.status IN ('warned','confirmed')
          AND s.is_active AND s.license_status='cleared' AND s.resource_type='study_guide'
          AND EXISTS (SELECT 1 FROM presentation_access WHERE user_id=:uid AND approved)
        HAVING count(*) = 1
    """),
        dict(qid=question_id, uid=UUID(user_id)),
    )
    if not passage:
        raise HTTPException(403, "Guide unavailable")
    token = re.sub("[^a-z0-9]", "", passage.lower())
    return {"anchors": [token[i : i + 60] for i in range(0, len(token) - 59, 40)]}
