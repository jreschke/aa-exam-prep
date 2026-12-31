"""
T038: seeds the taxonomy from NCCAA's official Certification Exam Content
Outline (Rev. 2021), sourced from the NCCAA Certification Examination
Handbook (https://nccaa.org/CertificationExamHandbook.pdf, pp. 13-35).
Weights are the exact percentages NCCAA publishes for each of the six
major content areas - these feed Question.taxonomy_category and can back
an exam-blueprint-weighted comprehensive quiz mode (FR-009's optional,
non-default mode) once enough content exists per category.

NCCAA "reserves the exclusive right to determine certification
examination content" and updates this outline periodically (last revision
2021 per a job analysis last performed that year, with the next expected
every 6-8 years) - re-verify against the current handbook before treating
this as authoritative for an active exam-prep cycle.

USAGE:
    python -m scripts.seed_taxonomy
Idempotent: re-running skips any (name, parent) pair that already exists.
"""
import asyncio

from sqlalchemy import select

from app.db import get_db
from app.models.orm import TaxonomyCategory

SEED_DATA = [
    {
        "name": "Principles of Anesthesia",
        "weight": 0.09,
        "subcategories": [
            "Preoperative Evaluation",
            "Administration of Anesthesia",
            "Fluid Management",
        ],
    },
    {
        "name": "Physiology, Pathophysiology, & Management",
        "weight": 0.19,
        "subcategories": [
            "Cardiovascular",
            "Hematology",
            "Respiratory",
            "Neurologic & Neuromuscular",
            "Renal & Genitourinary",
            "Hepatic & GI",
            "Metabolism, Endocrine, & Immunology",
        ],
    },
    {
        "name": "Instrumentation, Monitoring, & Anesthetic Delivery Systems",
        "weight": 0.15,
        "subcategories": [
            "Cardiovascular Monitoring",
            "Neurophysiologic Monitoring",
            "Respiratory Monitoring",
            "Anesthesia Machine & Circuits",
            "Physics & Mathematics",
        ],
    },
    {
        "name": "Subspecialty Care",
        "weight": 0.31,
        "subcategories": [
            "Obstetrics & Perinatal Management",
            "Pediatrics & Neonatal",
            "Geriatric",
            "Otolaryngology, Plastic Surgery, & Ophthalmology",
            "Orthopedics",
            "Anesthesia Outside the Operating Room",
            "Trauma",
            "General Surgery & Bariatrics",
            "Cardiothoracic & Vascular Surgery",
            "Ambulatory Surgery",
            "Gastrointestinal",
            "Neurosurgery",
            "Genitourinary and GYN",
            "Critical Care",
        ],
    },
    {
        "name": "Pharmacology",
        "weight": 0.18,
        "subcategories": [
            "Pharmacokinetics & Pharmacodynamics",
            "Inhalational Anesthetics",
            "Anesthetic Maintenance Agents",
            "Local Anesthetics",
            "Cardiovascular Drugs",
            "Non-Anesthetic Drugs and Adjuncts to Anesthesia",
        ],
    },
    {
        "name": "Regional Anesthesia & Pain Management",
        "weight": 0.08,
        "subcategories": [
            "Chronic & Acute Pain Management",
            "Peripheral Nerve Blocks",
            "Neuraxial Blocks",
            "Ultrasonography & Anatomic Landmarks",
        ],
    },
]


async def _get_existing(db, name: str, parent_id) -> TaxonomyCategory | None:
    result = await db.execute(
        select(TaxonomyCategory).where(
            TaxonomyCategory.name == name, TaxonomyCategory.parent_id == parent_id
        )
    )
    return result.scalar_one_or_none()


async def seed() -> None:
    db_gen = get_db()
    db = await anext(db_gen)

    created = 0
    skipped = 0

    for top_level in SEED_DATA:
        existing_top = await _get_existing(db, top_level["name"], None)
        if existing_top is not None:
            top_category = existing_top
            skipped += 1
        else:
            top_category = TaxonomyCategory(
                name=top_level["name"], parent_id=None, exam_blueprint_weight=top_level["weight"], version=1
            )
            db.add(top_category)
            await db.commit()
            await db.refresh(top_category)
            created += 1
            print(f"created: {top_category.name} ({top_level['weight']:.0%})")

        for sub_name in top_level["subcategories"]:
            existing_sub = await _get_existing(db, sub_name, top_category.id)
            if existing_sub is not None:
                skipped += 1
                continue
            sub_category = TaxonomyCategory(name=sub_name, parent_id=top_category.id, version=1)
            db.add(sub_category)
            await db.commit()
            created += 1
            print(f"  created: {sub_name}")

    print(f"done: {created} created, {skipped} already existed")


if __name__ == "__main__":
    asyncio.run(seed())
