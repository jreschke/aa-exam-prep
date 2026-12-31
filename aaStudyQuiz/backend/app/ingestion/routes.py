"""
Ingestion routes (T028). Registers a resource, lets an admin/ingestion
operator update its license status and activate it once cleared, and
accepts a PDF upload to chunk/embed/store (T027-extension).
"""
import shutil
import tempfile
import uuid
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require_admin
from app.db import get_db
from app.ingestion.ingest_document import ingest_pdf
from app.ingestion.license_gate import LicenseGateError
from app.ingestion.resources import (
    activate_resource,
    create_resource,
    get_resource,
    set_license_status,
)

router = APIRouter(prefix="/resources", tags=["ingestion"], dependencies=[Depends(require_admin)])


class ResourceCreate(BaseModel):
    name: str
    resource_type: str  # 'slide_deck' | 'study_guide' | 'primekg'


class ResourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    resource_type: str
    license_status: str
    is_active: bool


class LicenseStatusUpdate(BaseModel):
    license_status: Literal["unresolved", "cleared", "excluded"]


@router.post("", response_model=ResourceOut, status_code=201)
async def create_resource_endpoint(
    body: ResourceCreate,
    db: AsyncSession = Depends(get_db),
):
    # Every new resource starts unresolved/inactive - it must be explicitly
    # cleared via the license-status endpoint before it can be activated.
    resource = await create_resource(db, name=body.name, resource_type=body.resource_type)
    return resource


@router.patch("/{resource_id}/license-status", response_model=ResourceOut)
async def update_license_status_endpoint(
    resource_id: uuid.UUID,
    body: LicenseStatusUpdate,
    db: AsyncSession = Depends(get_db),
):
    try:
        return await set_license_status(db, resource_id, body.license_status)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{resource_id}/activate", response_model=ResourceOut)
async def activate_resource_endpoint(
    resource_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    try:
        return await activate_resource(db, resource_id)
    except LicenseGateError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


class IngestResult(BaseModel):
    chunks_stored: int


@router.post("/{resource_id}/ingest-pdf", response_model=IngestResult)
async def ingest_pdf_endpoint(
    resource_id: uuid.UUID,
    file: UploadFile,
    db: AsyncSession = Depends(get_db),
):
    """
    Upload a PDF (lecture slides, study guide) for an already-cleared
    resource. Rejects if the resource isn't 'cleared' yet (Constitution
    VII / FR-018) - upload the file only after the license-status endpoint
    has been used to clear it.
    """
    resource = await get_resource(db, resource_id)
    if resource is None:
        raise HTTPException(status_code=404, detail=f"no source_resource with id {resource_id}")
    if resource.license_status != "cleared":
        raise HTTPException(
            status_code=409,
            detail=f"resource license_status is '{resource.license_status}', not 'cleared' "
            f"(Constitution VII / FR-018) - clear it before uploading content",
        )

    # Stream the upload to a temp file, since pypdf needs a path/file-like
    # object and UploadFile's SpooledTemporaryFile isn't always seekable
    # the way pypdf expects across all environments.
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        shutil.copyfileobj(file.file, tmp)
        tmp_path = tmp.name

    try:
        chunks_stored = await ingest_pdf(db, resource_id, tmp_path)
    finally:
        Path(tmp_path).unlink(missing_ok=True)

    return IngestResult(chunks_stored=chunks_stored)
