"""
Dispute routes (T045). POST /disputes submits a structured dispute
(required-field validation lives on DisputeCreate itself, T018) and
immediately reverts the disputed question to 'warned' (T048 / FR-005).
POST /disputes/{id}/resolve is the human-reviewer action that either
validates the dispute (applying and logging a pipeline correction, T047)
or rejects it. GET /disputes/{id} (T066) is the NFR-002 audit-trail read
path - who disputed what, what evidence they gave, and what (if anything)
changed as a result - which previously had no HTTP-reachable endpoint even
though the underlying data was always fully recorded.
"""
import asyncio
import logging
import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user_id, require_admin
from app.db import get_db
from app.disputes.repository import create_dispute, get_dispute
from app.disputes.resolution import (
    DisputeAlreadyResolvedError,
    apply_pipeline_correction,
    attempt_auto_check,
    reject_dispute,
)
from app.models.orm import PipelineChange
from app.models.schemas import DisputeCreate

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/disputes", tags=["disputes"])

AUTO_CHECK_TIMEOUT_SECONDS = 5


class DisputeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    question_id: uuid.UUID
    status: str
    claimed_error: str
    user_source: str
    lead_locator: str | None = None


class PipelineChangeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    changed_component: str
    description: str
    created_at: datetime


class DisputeDetailOut(BaseModel):
    """NFR-002 audit-trail view: who disputed what, what evidence they gave, what changed."""

    id: uuid.UUID
    question_id: uuid.UUID
    user_id: uuid.UUID
    claimed_error: str
    user_source: str
    status: str
    resolution_notes: str | None
    created_at: datetime
    resolved_at: datetime | None
    pipeline_change: PipelineChangeOut | None


class DisputeResolve(BaseModel):
    outcome: Literal["validated", "rejected"]
    # matches the pipeline_change.changed_component CHECK constraint (migrations/005_pipeline_change.sql)
    changed_component: Literal["prompt", "retrieval_index", "knowledge_base", "question_direct_edit"] | None = None
    description: str | None = None  # required when outcome='validated'
    resolution_notes: str | None = None  # used when outcome='rejected'
    exclude_question: bool = False  # validated + no in-place fix - see apply_pipeline_correction's docstring
    remove_source_chunk: bool = False  # validated + grounded in non-content (e.g. an admin slide) - see same docstring


@router.post("", response_model=DisputeOut, status_code=201)
async def submit_dispute(
    body: DisputeCreate,
    db: AsyncSession = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
):
    try:
        dispute = await create_dispute(
            db,
            question_id=uuid.UUID(body.question_id),
            user_id=user_id,
            claimed_error=body.claimed_error,
            user_source=body.user_source,
            attempt_id=body.attempt_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    # The dispute is already saved. This lookup is a bonus for the reviewer, so a slow or
    # failing embedding service must not turn a saved dispute into an error for the user.
    try:
        lead = await asyncio.wait_for(attempt_auto_check(db, dispute.id), timeout=AUTO_CHECK_TIMEOUT_SECONDS)
    except Exception:
        logger.warning("dispute auto-check failed for %s", dispute.id, exc_info=True)
        lead = None

    return DisputeOut(
        id=dispute.id,
        question_id=dispute.question_id,
        status=dispute.status,
        claimed_error=dispute.claimed_error,
        user_source=dispute.user_source,
        lead_locator=lead.locator if lead else None,
    )


@router.get("/{dispute_id}", response_model=DisputeDetailOut, dependencies=[Depends(require_admin)])
async def get_dispute_detail(
    dispute_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    dispute = await get_dispute(db, dispute_id)
    if dispute is None:
        raise HTTPException(status_code=404, detail=f"no dispute with id {dispute_id}")

    pipeline_change = await db.get(PipelineChange, dispute.pipeline_change_id) if dispute.pipeline_change_id else None

    return DisputeDetailOut(
        id=dispute.id,
        question_id=dispute.question_id,
        user_id=dispute.user_id,
        claimed_error=dispute.claimed_error,
        user_source=dispute.user_source,
        status=dispute.status,
        resolution_notes=dispute.resolution_notes,
        created_at=dispute.created_at,
        resolved_at=dispute.resolved_at,
        pipeline_change=pipeline_change,
    )


@router.post("/{dispute_id}/resolve", response_model=DisputeOut, dependencies=[Depends(require_admin)])
async def resolve_dispute_endpoint(
    dispute_id: uuid.UUID,
    body: DisputeResolve,
    db: AsyncSession = Depends(get_db),
):
    if body.outcome == "validated":
        if not body.changed_component or not body.description:
            raise HTTPException(
                status_code=422, detail="changed_component and description are required when outcome='validated'"
            )
        try:
            await apply_pipeline_correction(
                db,
                dispute_id,
                changed_component=body.changed_component,
                description=body.description,
                exclude_question=body.exclude_question,
                remove_source_chunk=body.remove_source_chunk,
            )
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except DisputeAlreadyResolvedError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
    elif body.outcome == "rejected":
        try:
            await reject_dispute(db, dispute_id, resolution_notes=body.resolution_notes or "")
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except DisputeAlreadyResolvedError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
    else:
        raise HTTPException(status_code=422, detail=f"unknown outcome '{body.outcome}'")

    dispute = await get_dispute(db, dispute_id)
    return DisputeOut(
        id=dispute.id,
        question_id=dispute.question_id,
        status=dispute.status,
        claimed_error=dispute.claimed_error,
        user_source=dispute.user_source,
    )
