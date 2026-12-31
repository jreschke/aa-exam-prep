"""
Taxonomy routes (T037). Read access is open to any authenticated user
(quiz-taking needs to list categories); changes are admin-only.
"""
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user_id, require_admin
from app.db import get_db
from app.taxonomy.repository import create_category, get_category, list_categories, rename_category

router = APIRouter(prefix="/taxonomy", tags=["taxonomy"])


class CategoryCreate(BaseModel):
    name: str
    parent_id: uuid.UUID | None = None
    exam_blueprint_weight: float | None = None


class CategoryRename(BaseModel):
    name: str


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    parent_id: uuid.UUID | None
    exam_blueprint_weight: float | None
    version: int


@router.get("", response_model=list[CategoryOut])
async def list_categories_endpoint(
    parent_id: uuid.UUID | None = None,
    db: AsyncSession = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
):
    return await list_categories(db, parent_id=parent_id)


@router.get("/{category_id}", response_model=CategoryOut)
async def get_category_endpoint(
    category_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
):
    category = await get_category(db, category_id)
    if category is None:
        raise HTTPException(status_code=404, detail=f"no taxonomy_category with id {category_id}")
    return category


@router.post("", response_model=CategoryOut, status_code=201, dependencies=[Depends(require_admin)])
async def create_category_endpoint(
    body: CategoryCreate,
    db: AsyncSession = Depends(get_db),
):
    return await create_category(
        db, name=body.name, parent_id=body.parent_id, exam_blueprint_weight=body.exam_blueprint_weight
    )


@router.patch("/{category_id}", response_model=CategoryOut, dependencies=[Depends(require_admin)])
async def rename_category_endpoint(
    category_id: uuid.UUID,
    body: CategoryRename,
    db: AsyncSession = Depends(get_db),
):
    try:
        return await rename_category(db, category_id, body.name)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
