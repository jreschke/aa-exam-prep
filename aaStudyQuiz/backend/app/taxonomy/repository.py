"""
Taxonomy repository (T036). Constitution IV requires the taxonomy to be
versioned - `rename_category` bumps `version` on any actual name change,
so that other records tagging a category (Question.taxonomy_category_id)
stay auditable against what the category was called at tagging time. A
no-op rename (new name == old name) does not churn the version.
"""
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.orm import TaxonomyCategory


async def create_category(
    db: AsyncSession, *, name: str, parent_id: uuid.UUID | None = None, exam_blueprint_weight: float | None = None
) -> TaxonomyCategory:
    category = TaxonomyCategory(
        name=name, parent_id=parent_id, exam_blueprint_weight=exam_blueprint_weight, version=1
    )
    db.add(category)
    await db.commit()
    await db.refresh(category)
    return category


async def get_category(db: AsyncSession, category_id: uuid.UUID) -> TaxonomyCategory | None:
    return await db.get(TaxonomyCategory, category_id)


async def list_categories(db: AsyncSession, parent_id: uuid.UUID | None = None) -> list[TaxonomyCategory]:
    stmt = select(TaxonomyCategory)
    if parent_id is not None:
        stmt = stmt.where(TaxonomyCategory.parent_id == parent_id)
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def rename_category(db: AsyncSession, category_id: uuid.UUID, new_name: str) -> TaxonomyCategory:
    category = await db.get(TaxonomyCategory, category_id)
    if category is None:
        raise ValueError(f"no taxonomy_category with id {category_id}")

    if category.name != new_name:
        category.name = new_name
        category.version += 1
        await db.commit()
        await db.refresh(category)

    return category
