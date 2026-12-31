"""
T020 (Constitution VI / FR-009): comprehensive quiz sampling defaults to an
even distribution across all taxonomy sub-categories, then layers mastery
weighting (T051's sampling_weight) on top.
"""
import pytest

from app.quiz.sampler_comprehensive import compute_sample_distribution


def test_even_distribution_with_no_mastery_data():
    categories = ["airway", "pharmacology", "monitoring", "equipment"]
    mastery_by_category = {}  # no history for any category -> all unmastered

    dist = compute_sample_distribution(categories, mastery_by_category)

    # With no mastery data, every category should get equal share
    assert set(dist.keys()) == set(categories)
    shares = list(dist.values())
    assert all(abs(s - shares[0]) < 1e-9 for s in shares)
    assert pytest.approx(sum(shares), rel=1e-6) == 1.0


def test_mastered_category_weighted_down():
    categories = ["airway", "pharmacology"]
    mastery_by_category = {
        "airway": {"mastery_status": "mastered", "retention_preference": "reduced_rate"},
        "pharmacology": {"mastery_status": "unmastered", "retention_preference": "reduced_rate"},
    }

    dist = compute_sample_distribution(categories, mastery_by_category)

    assert dist["pharmacology"] > dist["airway"]
    assert pytest.approx(sum(dist.values()), rel=1e-6) == 1.0


def test_all_mastered_and_excluded_falls_back_evenly():
    # Edge case: if every category has zero weight, don't divide by zero -
    # fall back to even distribution so a quiz can still be generated.
    categories = ["airway", "pharmacology"]
    mastery_by_category = {
        "airway": {"mastery_status": "mastered", "retention_preference": "excluded"},
        "pharmacology": {"mastery_status": "mastered", "retention_preference": "excluded"},
    }

    dist = compute_sample_distribution(categories, mastery_by_category)
    assert pytest.approx(sum(dist.values()), rel=1e-6) == 1.0
