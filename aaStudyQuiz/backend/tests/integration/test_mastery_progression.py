"""
T062: mastery progression across multiple simulated sessions drives
sampler weighting as expected. Exercises the real chain: several calls to
mastery.repository.record_pass_result (what quiz/routes.py calls when a
category-mode session completes a full pass, T052) -> real MasteryRecord
rows -> mastery.repository.list_for_user (what quiz/routes.py fetches for
comprehensive-mode session creation) -> sampler_comprehensive.compute_sample_distribution.

Requires a live Postgres instance (DATABASE_URL) - skips cleanly without one.
"""
import os
import uuid

import pytest

from app.mastery.repository import list_for_user, record_pass_result, set_retention_preference
from app.models.orm import TaxonomyCategory
from app.quiz.sampler_comprehensive import compute_sample_distribution

pytestmark = pytest.mark.skipif(
    "DATABASE_URL" not in os.environ,
    reason="requires a live Postgres instance",
)


async def _mastery_by_category(db_session, user_id: str) -> dict[str, dict]:
    records = await list_for_user(db_session, user_id)
    return {str(r.sub_category_id): {"mastery_status": r.mastery_status, "retention_preference": r.retention_preference} for r in records}


@pytest.mark.asyncio
async def test_two_consecutive_perfect_passes_masters_and_reweights_sampling(db_session):
    user_id = str(uuid.uuid4())

    mastered_category = TaxonomyCategory(name=f"Airway {uuid.uuid4()}", version=1)
    unmastered_category = TaxonomyCategory(name=f"Pharmacology {uuid.uuid4()}", version=1)
    db_session.add_all([mastered_category, unmastered_category])
    await db_session.flush()

    # Before any history: even distribution (both treated as unmastered).
    distribution = compute_sample_distribution(
        [str(mastered_category.id), str(unmastered_category.id)],
        mastery_by_category=await _mastery_by_category(db_session, user_id),
    )
    assert distribution[str(mastered_category.id)] == pytest.approx(distribution[str(unmastered_category.id)])

    # First perfect pass: progress recorded, not yet mastered (FR-014 needs two).
    record = await record_pass_result(
        db_session,
        user_id=user_id,
        sub_category_id=mastered_category.id,
        pass_was_perfect=True,
        questions_in_pass=5,
        correct_in_pass=5,
    )
    assert record.consecutive_full_passes == 1
    assert record.mastery_status == "unmastered"

    # Second consecutive perfect pass: now mastered.
    record = await record_pass_result(
        db_session,
        user_id=user_id,
        sub_category_id=mastered_category.id,
        pass_was_perfect=True,
        questions_in_pass=5,
        correct_in_pass=5,
    )
    assert record.consecutive_full_passes == 2
    assert record.mastery_status == "mastered"
    assert record.attempts == 10
    assert record.correct_count == 10

    # Sampler should now weight the mastered category down relative to the untouched one.
    distribution = compute_sample_distribution(
        [str(mastered_category.id), str(unmastered_category.id)],
        mastery_by_category=await _mastery_by_category(db_session, user_id),
    )
    assert distribution[str(unmastered_category.id)] > distribution[str(mastered_category.id)]
    assert distribution[str(mastered_category.id)] == pytest.approx(distribution[str(unmastered_category.id)] * 0.25)


@pytest.mark.asyncio
async def test_a_miss_resets_progress_and_demotes_mastery(db_session):
    user_id = str(uuid.uuid4())
    category = TaxonomyCategory(name=f"Monitoring {uuid.uuid4()}", version=1)
    db_session.add(category)
    await db_session.flush()

    await record_pass_result(
        db_session, user_id=user_id, sub_category_id=category.id, pass_was_perfect=True, questions_in_pass=4, correct_in_pass=4
    )
    mastered = await record_pass_result(
        db_session, user_id=user_id, sub_category_id=category.id, pass_was_perfect=True, questions_in_pass=4, correct_in_pass=4
    )
    assert mastered.mastery_status == "mastered"

    demoted = await record_pass_result(
        db_session, user_id=user_id, sub_category_id=category.id, pass_was_perfect=False, questions_in_pass=4, correct_in_pass=3
    )
    assert demoted.consecutive_full_passes == 0
    assert demoted.mastery_status == "unmastered"
    assert demoted.attempts == 12
    assert demoted.correct_count == 11  # 4 + 4 + 3 - a miss demotes mastery but must not zero out accuracy


@pytest.mark.asyncio
async def test_excluded_retention_preference_zeroes_out_sampling_weight(db_session):
    user_id = str(uuid.uuid4())
    mastered_category = TaxonomyCategory(name=f"Regional Anesthesia {uuid.uuid4()}", version=1)
    unmastered_category = TaxonomyCategory(name=f"Subspecialty Care {uuid.uuid4()}", version=1)
    db_session.add_all([mastered_category, unmastered_category])
    await db_session.flush()

    for _ in range(2):
        await record_pass_result(
            db_session,
            user_id=user_id,
            sub_category_id=mastered_category.id,
            pass_was_perfect=True,
            questions_in_pass=3,
            correct_in_pass=3,
        )
    await set_retention_preference(db_session, user_id=user_id, sub_category_id=mastered_category.id, preference="excluded")

    distribution = compute_sample_distribution(
        [str(mastered_category.id), str(unmastered_category.id)],
        mastery_by_category=await _mastery_by_category(db_session, user_id),
    )
    assert distribution[str(mastered_category.id)] == 0.0
    assert distribution[str(unmastered_category.id)] == pytest.approx(1.0)
