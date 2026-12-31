"""
Repository for SourceResource (T025). Thin wrapper over the ORM model -
enforces the license gate (T026) before any activation, in addition to the
DB-level trigger.
"""
import uuid

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ingestion.license_gate import ensure_ingestable
from app.models.orm import Question, SourceResource


async def create_resource(
    db: AsyncSession, *, name: str, resource_type: str, license_status: str = "unresolved"
) -> SourceResource:
    resource = SourceResource(name=name, resource_type=resource_type, license_status=license_status)
    db.add(resource)
    await db.commit()
    await db.refresh(resource)
    return resource


async def get_resource(db: AsyncSession, resource_id: uuid.UUID) -> SourceResource | None:
    result = await db.execute(select(SourceResource).where(SourceResource.id == resource_id))
    return result.scalar_one_or_none()


async def activate_resource(db: AsyncSession, resource_id: uuid.UUID) -> SourceResource:
    resource = await get_resource(db, resource_id)
    if resource is None:
        raise ValueError(f"no source_resource with id {resource_id}")

    ensure_ingestable(resource.license_status)  # app-level check, fails fast with a clear message
    resource.is_active = True
    await db.commit()
    await db.refresh(resource)
    return resource


async def set_license_status(db: AsyncSession, resource_id: uuid.UUID, license_status: str) -> SourceResource:
    resource = await get_resource(db, resource_id)
    if resource is None:
        raise ValueError(f"no source_resource with id {resource_id}")

    resource.license_status = license_status
    if license_status != "cleared":
        # Withdrawing a license takes effect everywhere: no new questions from this resource
        # (retrieval needs is_active) and its existing questions stop being served. Re-clearing
        # does not bring those questions back - that stays a deliberate manual decision.
        resource.is_active = False
        await db.execute(
            update(Question)
            .where(Question.citation["source_resource_id"].as_string() == str(resource_id))
            .values(status="excluded")
            .execution_options(synchronize_session=False)
        )
    await db.commit()
    await db.refresh(resource)
    return resource
